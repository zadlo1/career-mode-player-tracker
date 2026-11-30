"""Szacowanie potencjału (POT) zawodnika.

Szacunek składa się z dwóch części:

1. Wzór bazowy, dopasowany do zawodników z gry (``potential_coefs.py``): różnica
   POT - OVR z wieku, OVR i wartości oraz poprawka za tempo rozwoju. Działa od razu,
   także przy pustej bazie.
2. Historia Twojej bazy: zawodnicy, którzy skończyli już rozwój (mają sezon w wieku
   ``MATURE_AGE`` lub starszym), pokazują, o ile naprawdę urośli z podobnego punktu
   startu. Podobieństwo liczy się z wieku, OVR, wartości rynkowej i pozycji.
   Wartość jest porównywana z typową wartością na tej samej pozycji (model wartości
   uczony na całej bazie), bo gra wycenia np. obrońców niżej niż napastników
   o tym samym OVR.

Udział bazy w szacunku to ``n / (n + PRIOR_STRENGTH)``, gdzie ``n`` to ważona liczba
podobnych zawodników. Im więcej podobnych przypadków w bazie, tym bardziej szacunek
opiera się na nich, a wzór bazowy zostaje tylko punktem wyjścia.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from careertracker.domain.positions import POSITION_GROUPS, POSITIONS
from careertracker.domain.potential_coefs import WITH_VALUE, WITHOUT_VALUE

# ---------- wzór bazowy ----------

# Krzywa wartości: wartość rynkowa w dojrzałym wieku rośnie wykładniczo z OVR.
BASE_OVR = 60
BASE_VALUE = 200_000
VALUE_SLOPE = 0.231  # przyrost ln(wartości) na 1 punkt OVR

# Po 28. roku życia wartość spada niezależnie od OVR.
AGE_VALUE_FACTOR = {29: 0.93, 30: 0.80, 31: 0.65, 32: 0.50, 33: 0.40, 34: 0.30}
OLD_VALUE_FACTOR = 0.20

# Wiek w bazie to wiek na początek roku, a w grze (wzorce w potential_coefs.py)
# średnio o pół roku więcej.
AGE_SHIFT = 0.5
MIN_MODEL_AGE, MAX_MODEL_AGE = 15.5, 29.5
MIN_LN_VALUE, MAX_LN_VALUE = math.log(10_000), math.log(250_000_000)

# Maksymalna realna różnica potencjał - OVR dla danego wieku.
MAX_GAP = {
    17: 30,
    18: 28,
    19: 25,
    20: 22,
    21: 18,
    22: 15,
    23: 12,
    24: 10,
    25: 8,
    26: 6,
    27: 4,
    28: 3,
    29: 2,
}

# Typowy roczny przyrost OVR w danym wieku.
EXPECTED_GROWTH = {
    17: 4.5,
    18: 4.0,
    19: 3.5,
    20: 3.0,
    21: 2.5,
    22: 2.0,
    23: 1.5,
    24: 1.0,
    25: 0.5,
    26: 0.2,
    27: 0.0,
    28: 0.0,
    29: -0.5,
}

TREND_WEIGHTS = (1.0, 0.6, 0.35)
TREND_GAIN = 0.5
TREND_LIMIT = 3.0
SMOOTHING = 0.25  # udział poprzedniej estymaty w nowej
LAST_POTENTIAL_AGE = 28

# ---------- nauka z bazy ----------

# Zawodnik z sezonem w tym wieku lub starszym ma "wynik końcowy" (skończony rozwój).
MATURE_AGE = 26

# Wzór bazowy liczy się jak tylu podobnych zawodników z bazy.
PRIOR_STRENGTH = 3.0

# Skale podobieństwa: o tyle mogą się różnić sezony, żeby nadal były "podobne".
AGE_SCALE = 1.25  # lata
OVR_SCALE = 4.0  # punkty OVR
VALUE_SCALE = 0.35  # ln(wartość / typowa wartość), 0.35 to ok. 40% różnicy
SAME_GROUP_WEIGHT = 0.6  # inna pozycja w tej samej formacji (np. CB i LB)
OTHER_GROUP_WEIGHT = 0.3  # inna formacja w polu (np. CB i ST)
MISSING_VALUE_WEIGHT = 0.4  # sezon z bazy bez wartości, gdy szacowany ją ma
MIN_SIMILARITY = 0.02
RESIDUAL_LIMIT = 12.0

# Model typowej wartości: kary (ridge) za odchodzenie od krzywej bazowej.
# Większa kara = potrzeba więcej sezonów, żeby baza zmieniła krzywą.
VALUE_AGE_BANDS = ((0, 20), (21, 23), (24, 26), (27, 29), (30, 99))
VALUE_GROUPS = ("GK", "DEF", "MID", "ATT")
RIDGE_GENERAL = 4.0
RIDGE_GROUP = 4.0
RIDGE_POSITION = 8.0
MAX_VALUE_SURPLUS = 2.5


def base_value(ovr: float) -> float:
    return BASE_VALUE * math.exp(VALUE_SLOPE * (ovr - BASE_OVR))


def _age_value_factor(age: int) -> float:
    if age <= 28:
        return 1.0
    return AGE_VALUE_FACTOR.get(age, OLD_VALUE_FACTOR)


def _lookup(table: dict, age: int, default_low: float, default_high: float) -> float:
    if age in table:
        return table[age]
    return default_low if age < min(table) else default_high


def max_gap(age: int) -> float:
    return _lookup(MAX_GAP, age, MAX_GAP[17], 0)


def expected_growth(age: int) -> float:
    if age > 29:
        return -1.0 - 0.5 * (age - 30)
    return _lookup(EXPECTED_GROWTH, age, EXPECTED_GROWTH[17], -0.5)


def _design(age: float, ovr: float, ln_value: float, gk: int, with_value: bool) -> list:
    a = (age - 22) / 4
    o = (ovr - 65) / 10
    if with_value:
        v = (ln_value - 13.5) / 2
        base = [1.0, o, v, float(gk), o * o, v * v, o * v]
    else:
        base = [1.0, o, float(gk), o * o]
    return [b * a**power for power in range(4) for b in base]


def value_signal(ovr: float, age: int, value, is_gk: bool = False):
    """Zwraca (różnica POT - OVR wg wzoru z gry, nadwyżka wartości w punktach OVR)."""
    age_eff = min(max(age + AGE_SHIFT, MIN_MODEL_AGE), MAX_MODEL_AGE)
    ovr_c = min(max(ovr, 40), 92)
    has_value = value is not None and value > 0
    if has_value:
        ln_value = min(max(math.log(value), MIN_LN_VALUE), MAX_LN_VALUE)
        coef, features = WITH_VALUE, _design(age_eff, ovr_c, ln_value, int(is_gk), True)
        expected = base_value(ovr) * _age_value_factor(age)
        extra = math.log(value / expected) / VALUE_SLOPE
    else:
        coef, features = WITHOUT_VALUE, _design(age_eff, ovr_c, 0.0, int(is_gk), False)
        extra = 0.0
    gap = float(np.dot(coef, features))
    return max(0.0, gap), extra


def development_trend(history: list) -> float:
    """Średnia nadwyżka wzrostu OVR ponad typowy wzrost dla wieku."""
    surpluses = []
    for prev, cur in zip(history, history[1:], strict=False):
        years = max(1, cur["age"] - prev["age"])
        expected = sum(expected_growth(prev["age"] + i) for i in range(years))
        surpluses.append((cur["ovr"] - prev["ovr"]) - expected)
    recent = surpluses[::-1][: len(TREND_WEIGHTS)]
    if not recent:
        return 0.0
    weights = TREND_WEIGHTS[: len(recent)]
    return sum(w * s for w, s in zip(weights, recent, strict=True)) / sum(weights)


def _num(value):
    if value is None or value != value:
        return None
    return value


def _position(season: dict, default_position) -> str:
    return str(season.get("position") or default_position or "").upper()


def _group(position: str) -> str:
    return POSITION_GROUPS.get(position, "MID")


# ---------- typowa wartość rynkowa (uczona na bazie) ----------


def _value_features(ovr: float, age: int, position: str) -> np.ndarray:
    age_bands = [float(lo <= age <= hi) for lo, hi in VALUE_AGE_BANDS]
    group = _group(position)
    groups = [float(group == g) for g in VALUE_GROUPS]
    positions = [float(position == p) for p in POSITIONS]
    return np.array([1.0, (ovr - 70) / 10, *age_bands, *groups, *positions])


def _value_penalties() -> np.ndarray:
    general = [RIDGE_GENERAL] * (2 + len(VALUE_AGE_BANDS))
    return np.array(
        general + [RIDGE_GROUP] * len(VALUE_GROUPS) + [RIDGE_POSITION] * len(POSITIONS)
    )


def _prior_ln_value(ovr: float, age: int) -> float:
    return math.log(base_value(ovr) * _age_value_factor(age))


@dataclass
class ValueModel:
    """Typowa wartość rynkowa dla OVR, wieku i pozycji.

    Punkt wyjścia to krzywa bazowa (wykładnicza w OVR, spadek po 28. roku życia),
    a sezony z bazy przesuwają ją osobno dla wieku, formacji i konkretnej pozycji.
    """

    coef: np.ndarray | None = None
    samples: int = 0
    samples_by_position: dict = field(default_factory=dict)

    def expected_ln_value(self, ovr: float, age: int, position: str) -> float:
        prior = _prior_ln_value(ovr, age)
        if self.coef is None:
            return prior
        return prior + float(self.coef @ _value_features(ovr, age, position))

    def expected_value(self, ovr: float, age: int, position: str) -> float:
        return math.exp(self.expected_ln_value(ovr, age, position))

    def surplus(self, ovr: float, age: int, value, position: str):
        """ln(wartość / typowa wartość na tej pozycji) albo None bez wartości."""
        if value is None or value <= 0:
            return None
        raw = math.log(value) - self.expected_ln_value(ovr, age, position)
        return max(-MAX_VALUE_SURPLUS, min(MAX_VALUE_SURPLUS, raw))

    def position_offset(self, position: str) -> float:
        """Różnica typowej wartości pozycji (w ln) względem krzywej bazowej."""
        if self.coef is None:
            return 0.0
        n_general = 2 + len(VALUE_AGE_BANDS)
        group_index = n_general + VALUE_GROUPS.index(_group(position))
        position_index = n_general + len(VALUE_GROUPS) + POSITIONS.index(position)
        return float(self.coef[0] + self.coef[group_index] + self.coef[position_index])


def train_value_model(players: list) -> ValueModel:
    """Uczy typową wartość na wszystkich sezonach z wartością, OVR i wiekiem."""
    rows, targets, counts = [], [], {}
    for history in players:
        for s in history.seasons:
            ovr, age, value = (
                _num(s.get("ovr")),
                _num(s.get("age")),
                _num(s.get("value_eur")),
            )
            if ovr is None or age is None or value is None or value <= 0:
                continue
            position = _position(s, history.default_position)
            if position not in POSITION_GROUPS:
                continue
            rows.append(_value_features(ovr, int(age), position))
            targets.append(math.log(value) - _prior_ln_value(ovr, int(age)))
            counts[position] = counts.get(position, 0) + 1
    if not rows:
        return ValueModel()
    X = np.array(rows)
    y = np.array(targets)
    coef = np.linalg.solve(X.T @ X + np.diag(_value_penalties()), X.T @ y)
    return ValueModel(coef, len(rows), counts)


# ---------- analiza sezonów ----------


@dataclass
class PlayerHistory:
    player_id: object
    seasons: list  # od najstarszego
    default_position: str | None = None


@dataclass
class _Point:
    """Sezon zawodnika opisany cechami używanymi do szacowania."""

    ovr: int
    age: int
    position: str
    group: str
    has_value: bool
    surplus: float | None  # wartość względem typowej dla pozycji
    prior_gap: float  # różnica POT - OVR wg wzoru bazowego


def _analyze(seasons: list, default_position, value_model: ValueModel) -> list:
    """Dla każdego sezonu: _Point albo None (brak OVR lub wieku)."""
    results = []
    history = []
    for s in seasons:
        ovr, age, value = (
            _num(s.get("ovr")),
            _num(s.get("age")),
            _num(s.get("value_eur")),
        )
        if ovr is None or age is None:
            results.append(None)
            continue

        ovr, age = int(ovr), int(age)
        history.append({"ovr": ovr, "age": age})
        position = _position(s, default_position)
        has_value = value is not None and value > 0
        prior_gap = 0.0
        if age <= LAST_POTENTIAL_AGE:
            gap, _ = value_signal(ovr, age, value, position == "GK")
            youth = min(1.0, (LAST_POTENTIAL_AGE + 1 - age) / 8)
            trend = development_trend(history)
            adjustment = max(-TREND_LIMIT, min(TREND_LIMIT, TREND_GAIN * trend * youth))
            prior_gap = max(0.0, min(gap + adjustment, max_gap(age)))
        results.append(
            _Point(
                ovr=ovr,
                age=age,
                position=position,
                group=_group(position),
                has_value=has_value,
                surplus=value_model.surplus(ovr, age, value, position)
                if position in POSITION_GROUPS
                else None,
                prior_gap=prior_gap,
            )
        )
    return results


@dataclass
class _Sample:
    point: _Point
    residual: float  # (prawdziwy przyrost do szczytu) - (przyrost wg wzoru bazowego)


@dataclass
class PotentialModel:
    """Wiedza z bazy: typowe wartości i przebiegi karier dojrzałych zawodników."""

    value_model: ValueModel = field(default_factory=ValueModel)
    samples_by_player: dict = field(default_factory=dict)
    mature_players: int = 0

    @property
    def samples(self) -> int:
        return sum(len(s) for s in self.samples_by_player.values())

    @property
    def active(self) -> bool:
        return bool(self.samples_by_player)

    def db_correction(self, point: _Point, exclude=None) -> tuple[float, float]:
        """Zwraca (poprawka wzoru bazowego w punktach, liczba podobnych zawodników).

        Każdy zawodnik z bazy liczy się najwyżej raz (waga jego najbardziej podobnego
        sezonu), żeby kilka bliskich sezonów jednej osoby nie zdominowało wyniku.
        """
        total_weight = 0.0
        weighted = 0.0
        for player_id, samples in self.samples_by_player.items():
            if exclude is not None and player_id == exclude:
                continue
            best, sum_w, sum_wr = 0.0, 0.0, 0.0
            for sample in samples:
                w = similarity(point, sample.point)
                if w < MIN_SIMILARITY:
                    continue
                best = max(best, w)
                sum_w += w
                sum_wr += w * sample.residual
            if sum_w:
                total_weight += best
                weighted += best * (sum_wr / sum_w)
        if not total_weight:
            return 0.0, 0.0
        return weighted / (total_weight + PRIOR_STRENGTH), total_weight


def similarity(a: _Point, b: _Point) -> float:
    """Podobieństwo dwóch sezonów (0-1) z wieku, OVR, wartości i pozycji."""
    if (a.position == "GK") != (b.position == "GK"):
        return 0.0
    if a.position == b.position:
        w = 1.0
    elif a.group == b.group:
        w = SAME_GROUP_WEIGHT
    else:
        w = OTHER_GROUP_WEIGHT
    d = ((a.age - b.age) / AGE_SCALE) ** 2 + ((a.ovr - b.ovr) / OVR_SCALE) ** 2
    if a.surplus is not None:
        if b.surplus is None:
            w *= MISSING_VALUE_WEIGHT
        else:
            d += ((a.surplus - b.surplus) / VALUE_SCALE) ** 2
    return w * math.exp(-0.5 * d)


def train_model(players: list) -> PotentialModel:
    """Uczy model na historii bazy (lista PlayerHistory, sezony od najstarszego).

    Próbka to sezon w wieku do ``LAST_POTENTIAL_AGE`` zawodnika, który ma też sezon
    w wieku ``MATURE_AGE``+. Wynik próbki to najwyższy OVR osiągnięty od tego sezonu.
    """
    value_model = train_value_model(players)
    samples_by_player = {}
    for history in players:
        points = [
            p
            for p in _analyze(history.seasons, history.default_position, value_model)
            if p
        ]
        if not points or max(p.age for p in points) < MATURE_AGE:
            continue
        samples = []
        future_peak = 0
        for p in reversed(points):
            future_peak = max(future_peak, p.ovr)
            if p.age > LAST_POTENTIAL_AGE:
                continue
            residual = (future_peak - p.ovr) - p.prior_gap
            residual = max(-RESIDUAL_LIMIT, min(RESIDUAL_LIMIT, residual))
            samples.append(_Sample(p, residual))
        if samples:
            samples_by_player[history.player_id] = samples
    return PotentialModel(value_model, samples_by_player, len(samples_by_player))


def train_from_rows(season_rows: list, start_positions: dict) -> PotentialModel:
    """Jak train_model, ale z płaskiej listy sezonów (z kluczami player_id i season)."""
    by_player = {}
    for row in season_rows:
        by_player.setdefault(row["player_id"], []).append(row)
    return train_model(
        [
            PlayerHistory(
                pid, sorted(rows, key=lambda r: r["season"]), start_positions.get(pid)
            )
            for pid, rows in by_player.items()
        ]
    )


def estimate_potentials(
    seasons: list,
    default_position=None,
    model: PotentialModel | None = None,
    player_id=None,
) -> list:
    """Szacunek POT dla każdego sezonu (od najstarszego) albo None bez OVR/wieku.

    Wynik sezonu: ``pot`` (szacowany potencjał), ``prior_pot`` (sam wzór bazowy),
    ``has_value`` (czy była wartość rynkowa), ``db_share`` (udział bazy, 0-1)
    i ``similar`` (ważona liczba podobnych zawodników z bazy). ``player_id`` pomija
    w nauce samego szacowanego zawodnika, żeby nie "znał" własnej przyszłości.
    """
    model = model or PotentialModel()
    results = []
    previous = previous_prior = None

    for point in _analyze(seasons, default_position, model.value_model):
        if point is None:
            results.append(None)
            continue

        ovr, age = point.ovr, point.age
        correction, similar = 0.0, 0.0
        if age > LAST_POTENTIAL_AGE:
            pot = prior_pot = float(ovr)
        else:
            correction, similar = model.db_correction(point, exclude=player_id)
            limit = max_gap(age)
            prior_pot = ovr + point.prior_gap
            pot = ovr + max(0.0, min(point.prior_gap + correction, limit))
            if previous is not None:
                pot = (1 - SMOOTHING) * pot + SMOOTHING * previous
                prior_pot = (1 - SMOOTHING) * prior_pot + SMOOTHING * previous_prior

        pot = max(float(ovr), min(99.0, pot))
        prior_pot = max(float(ovr), min(99.0, prior_pot))
        previous, previous_prior = pot, prior_pot
        results.append(
            {
                "pot": int(round(pot)),
                "prior_pot": int(round(prior_pot)),
                "has_value": point.has_value,
                "db_share": similar / (similar + PRIOR_STRENGTH) if similar else 0.0,
                "similar": similar,
            }
        )

    return results
