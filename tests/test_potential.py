import pytest

from careertracker.domain import potential as pot
from careertracker.domain.seasons import next_season


def season(ovr, age, value=None, position="ST", matches=30, goals=8, assists=3):
    return {
        "ovr": ovr,
        "age": age,
        "value_eur": value,
        "position": position,
        "matches": matches,
        "goals": goals,
        "assists": assists,
    }


def pots(seasons, **kwargs):
    return [r["pot"] if r else None for r in pot.estimate_potentials(seasons, **kwargs)]


# ---------- krzywe pomocnicze (wartości kontrolne z wersji Streamlit) ----------


@pytest.mark.parametrize(
    ("age", "gap"),
    [(15, 30), (17, 30), (20, 22), (25, 8), (29, 2), (30, 0), (35, 0)],
)
def test_max_gap_by_age(age, gap):
    assert pot.max_gap(age) == gap


@pytest.mark.parametrize(
    ("age", "growth"),
    [(15, 4.5), (17, 4.5), (20, 3.0), (25, 0.5), (29, -0.5), (30, -1.0), (35, -3.5)],
)
def test_expected_growth_by_age(age, growth):
    assert pot.expected_growth(age) == pytest.approx(growth)


def test_max_gap_never_grows_with_age():
    gaps = [pot.max_gap(age) for age in range(15, 40)]
    assert gaps == sorted(gaps, reverse=True)


def test_base_value_is_exponential_in_ovr():
    assert pot.base_value(60) == 200_000
    assert pot.base_value(70) == pytest.approx(2_014_885, rel=1e-4)
    assert pot.base_value(80) == pytest.approx(20_298_806, rel=1e-4)
    assert pot.base_value(71) > pot.base_value(70)


@pytest.mark.parametrize(
    ("args", "gap", "extra"),
    [
        ((70, 19, 5_000_000, False), 15.204, 3.935),
        ((70, 19, None, False), 12.693, 0.0),
        ((70, 19, 5_000_000, True), 16.809, 3.935),
        ((80, 24, 40_000_000, False), 3.684, 2.936),
        ((65, 29, 1_000_000, False), 0.291, 2.281),
        ((50, 16, 100_000, False), 9.856, 6.999),
    ],
)
def test_value_signal_regression(args, gap, extra):
    got_gap, got_extra = pot.value_signal(*args)
    assert got_gap == pytest.approx(gap, abs=1e-3)
    assert got_extra == pytest.approx(extra, abs=1e-3)


# ---------- trend rozwoju ----------


def test_trend_without_history_is_zero():
    assert pot.development_trend([]) == 0.0
    assert pot.development_trend([{"age": 18, "ovr": 60}]) == 0.0


def test_trend_matches_expected_growth_is_zero():
    history = [{"age": 18, "ovr": 60}, {"age": 19, "ovr": 64}]
    assert pot.development_trend(history) == pytest.approx(0.0)


def test_trend_is_positive_for_fast_growth_and_negative_for_stagnation():
    fast = [{"age": 18, "ovr": 60}, {"age": 19, "ovr": 70}]
    stagnation = [{"age": 18, "ovr": 60}, {"age": 19, "ovr": 60}]
    assert pot.development_trend(fast) == pytest.approx(6.0)
    assert pot.development_trend(stagnation) == pytest.approx(-4.0)


# ---------- szacowanie POT (bez modelu) ----------


def test_young_player_who_keeps_growing():
    youth = [
        season(62, 17, 800_000),
        season(68, 18, 2_500_000),
        season(74, 19, 9_000_000),
        season(79, 20, 22_000_000),
    ]
    assert pots(youth) == [76, 80, 85, 86]


def test_estimate_without_value_is_flagged():
    result = pot.estimate_potentials([season(62, 17), season(68, 18)])
    assert [(r["pot"], r["has_value"]) for r in result] == [(80, False), (82, False)]


def test_potential_equals_ovr_after_last_potential_age():
    veteran = [season(80, 29, 30_000_000), season(79, 30, 20_000_000), season(78, 31)]
    assert pots(veteran) == [80, 79, 78]


def test_seasons_without_ovr_or_age_have_no_estimate():
    seasons = [{"ovr": None, "age": 20}, {"ovr": 70, "age": None}, season(70, 20)]
    result = pot.estimate_potentials(seasons)
    assert result[:2] == [None, None]
    assert (result[2]["pot"], result[2]["has_value"]) == (81, False)


def test_goalkeepers_are_estimated_with_their_own_signal():
    keepers = [
        season(60, 18, 500_000, "GK", 20, 8, 0),
        season(66, 19, 1_500_000, "GK", 30, 12, 0),
    ]
    assert pots(keepers) == [72, 77]


def test_default_position_is_used_when_season_has_none():
    row = {"ovr": 66, "age": 19, "value_eur": 1_500_000, "matches": 30, "goals": 12}
    assert pots([{**row, "assists": 0}], default_position="GK") == [78]


def test_missing_numbers_in_dataframe_style_nan_are_ignored():
    row = season(70, 20, float("nan"), matches=float("nan"), goals=float("nan"))
    result = pot.estimate_potentials([row])
    assert result[0]["has_value"] is False
    assert 70 <= result[0]["pot"] <= 99


def test_very_high_rating_is_capped_at_99():
    assert pots([season(95, 21, 150_000_000)]) == [95]


@pytest.mark.parametrize("position", ["ST", "GK"])
@pytest.mark.parametrize("value", [None, 100_000, 5_000_000, 100_000_000])
def test_potential_is_always_between_ovr_and_99(position, value):
    for ovr in range(40, 96, 5):
        for age in range(16, 36):
            result = pot.estimate_potentials([season(ovr, age, value, position)])[0]
            assert ovr <= result["pot"] <= 99
            if age > pot.LAST_POTENTIAL_AGE:
                assert result["pot"] == ovr


@pytest.mark.parametrize("ovr", [55, 70])
def test_potential_gap_shrinks_with_age_for_typical_players(ovr):
    gaps = [pots([season(ovr, age)])[0] - ovr for age in range(16, 30)]
    assert gaps == sorted(gaps, reverse=True)


# ---------- uczenie modelu z bazy ----------


def make_player(start_ovr, growth, first_age=18, value=400_000, position="ST"):
    """Sezony zawodnika: wiek rośnie o 1, OVR wg listy przyrostów, wartość x1.5/rok."""
    seasons, ovr, label = [], start_ovr, "2020/21"
    for i, step in enumerate([0, *growth]):
        ovr += step
        row = season(ovr, first_age + i, int(value * 1.5**i), position)
        seasons.append({**row, "season": label})
        label = next_season(label)
    return seasons


GROWTH = [3, 3, 2, 2, 1, 1, 1, 0, 0]  # sezony w wieku 18-27
BOOM = [6, 6, 5, 4, 2, 1, 0, 0, 0]  # dużo szybszy rozwój niż we wzorze


def history(pid, seasons, position="ST"):
    return pot.PlayerHistory(pid, seasons, position)


def mature_players(count, growth=GROWTH, position="ST", start=60):
    return [
        history(i, make_player(start, growth, position=position), position)
        for i in range(count)
    ]


def test_empty_model_gives_pure_base_formula():
    model = pot.train_model([])
    assert not model.active
    assert (model.mature_players, model.samples) == (0, 0)
    youth = [season(62, 17, 800_000), season(68, 18, 2_500_000)]
    for r in pot.estimate_potentials(youth, model=model):
        assert r["pot"] == r["prior_pot"]
        assert r["db_share"] == 0.0
        assert r["similar"] == 0.0


def test_young_players_are_not_counted_as_mature():
    young = [history(i, make_player(55, [3, 3, 2], first_age=17)) for i in range(10)]
    model = pot.train_model(young)
    assert model.mature_players == 0
    assert not model.active


def test_mature_players_become_samples():
    model = pot.train_model(mature_players(5))
    assert model.active
    assert model.mature_players == 5
    assert model.samples == 5 * (len(GROWTH) + 1)


def test_database_history_pulls_estimate_towards_real_outcomes():
    """Gdy podobni zawodnicy w bazie rozwijali się szybciej, szacunek rośnie."""
    young = make_player(60, BOOM[:1])  # 18 i 19 lat
    few = pot.estimate_potentials(young, "ST", pot.train_model(mature_players(2, BOOM)))
    model = pot.train_model(mature_players(20, BOOM))
    many = pot.estimate_potentials(young, "ST", model)
    assert many[-1]["pot"] > many[-1]["prior_pot"]
    assert many[-1]["pot"] >= few[-1]["pot"]
    assert many[-1]["db_share"] > few[-1]["db_share"] > 0
    assert many[-1]["db_share"] > 0.7


def test_database_history_can_also_lower_the_estimate():
    stagnation = [1, 1, 0, 0, 0, 0, 0, 0, 0]
    model = pot.train_model(mature_players(20, stagnation))
    young = make_player(60, stagnation[:1])
    result = pot.estimate_potentials(young, "ST", model)[-1]
    assert result["pot"] < result["prior_pot"]


def test_dissimilar_players_have_little_influence():
    """Doświadczeni 85-tkowie nie mówią nic o 17-latku z OVR 55."""
    model = pot.train_model(mature_players(20, BOOM, start=80))
    young = [season(55, 17, 300_000)]
    result = pot.estimate_potentials(young, "ST", model)[0]
    assert result["similar"] < 0.1
    assert abs(result["pot"] - result["prior_pot"]) <= 1


def test_goalkeepers_learn_only_from_goalkeepers():
    model = pot.train_model(mature_players(20, BOOM, position="ST"))
    keeper = make_player(60, [6], position="GK")
    result = pot.estimate_potentials(keeper, "GK", model)[-1]
    assert result["similar"] == 0.0
    assert result["pot"] == result["prior_pot"]


def test_same_position_weighs_more_than_other_positions():
    model = pot.train_model(mature_players(10, BOOM, position="ST"))
    as_st = pot.estimate_potentials(make_player(60, [6], position="ST"), "ST", model)
    as_cb = pot.estimate_potentials(make_player(60, [6], position="CB"), "CB", model)
    assert as_st[-1]["similar"] > as_cb[-1]["similar"] > 0


def test_player_is_not_trained_on_his_own_future():
    model = pot.train_model([history("me", make_player(60, BOOM))])
    own = make_player(60, BOOM)
    assert pot.estimate_potentials(own, "ST", model)[0]["similar"] > 0
    excluded = pot.estimate_potentials(own, "ST", model, player_id="me")
    assert all(r["similar"] == 0.0 for r in excluded)


def test_estimates_with_active_model_stay_in_bounds():
    model = pot.train_model(mature_players(20, BOOM) + mature_players(20, [0] * 9))
    for ovr in range(45, 95, 5):
        for age in range(16, 33):
            for value in (None, 300_000, 20_000_000):
                r = pot.estimate_potentials([season(ovr, age, value)], "ST", model)[0]
                assert ovr <= r["pot"] <= min(99, ovr + pot.max_gap(age) + 1)
                assert 0.0 <= r["db_share"] < 1.0


def test_train_from_rows_matches_train_model():
    players = mature_players(7)
    rows = [{**s, "player_id": h.player_id} for h in players for s in h.seasons]
    starts = {h.player_id: h.default_position for h in players}
    from_rows = pot.train_from_rows(rows, starts)
    direct = pot.train_model(players)
    assert from_rows.mature_players == direct.mature_players
    assert from_rows.samples == direct.samples


# ---------- typowa wartość na pozycji ----------


def priced_players(position, factor, count=6):
    """Zawodnicy wyceniani `factor` razy krzywej bazowej, bez sezonów z dojrzałości."""
    players = []
    for i in range(count):
        seasons = []
        for age, ovr in ((22, 66 + i), (23, 68 + i), (24, 70 + i)):
            value = int(pot.base_value(ovr) * factor)
            seasons.append(season(ovr, age, value, position))
        players.append(history(f"{position}{i}", seasons, position))
    return players


def test_empty_value_model_uses_base_curve():
    model = pot.train_value_model([])
    assert model.expected_value(70, 24, "CB") == pytest.approx(pot.base_value(70))
    assert model.position_offset("ST") == 0.0
    assert model.surplus(70, 24, None, "ST") is None


def test_value_model_learns_that_positions_are_priced_differently():
    model = pot.train_value_model(priced_players("ST", 1.6) + priced_players("CB", 0.6))
    assert model.samples == 36
    assert model.samples_by_position == {"ST": 18, "CB": 18}
    assert model.position_offset("ST") > 0 > model.position_offset("CB")
    assert model.expected_value(70, 23, "ST") > 2 * model.expected_value(70, 23, "CB")


def test_value_surplus_is_relative_to_the_position():
    """Ta sama kwota to dużo dla obrońcy i mało dla napastnika."""
    model = pot.train_value_model(priced_players("ST", 1.6) + priced_players("CB", 0.6))
    value = pot.base_value(70)
    assert model.surplus(70, 23, value, "CB") > 0 > model.surplus(70, 23, value, "ST")


def test_value_relative_to_position_drives_similarity():
    """Drogi (jak na obrońcę) obrońca jest podobny do drogich obrońców z bazy."""
    model = pot.train_value_model(priced_players("ST", 1.6) + priced_players("CB", 0.6))

    def cb(factor):
        row = season(70, 23, factor * pot.base_value(70), "CB")
        return pot._analyze([row], "CB", model)[0]

    assert pot.similarity(cb(0.6), cb(0.3)) > pot.similarity(cb(2.0), cb(0.3))
