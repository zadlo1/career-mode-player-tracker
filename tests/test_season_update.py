from careertracker.services import season_update as svc


def player(pid, name, position="ST", status=None, age=20, ovr=70, value=1_000_000):
    return {
        "id": pid,
        "shown_name": name,
        "position": position,
        "squad_status": status,
        "age": age,
        "ovr": ovr,
        "value_eur": value,
        "game": 26,
        "managed_club": "Lech",
    }


SQUAD = [
    player(1, "Napastnik"),
    player(2, "Bramkarz", "GK", age=30, ovr=80),
    player(3, "Stary", age=25),
    player(4, "Nowy", "CB", age=None, ovr=None, value=None),
    player(5, "Odszedł", status="left"),
]
SEASONS = [
    {"player_id": 1, "season": "2026/27"},
    {"player_id": 2, "season": "2026/27"},
    {"player_id": 3, "season": "2025/26"},
    {"player_id": 5, "season": "2026/27"},
]


def test_start_table():
    table = svc.build_start_table(SQUAD, SEASONS)
    assert table.career_latest == "2026/27"
    assert table.suggested_label == "2027/28"
    rows = {r.name: r for r in table.rows}
    assert "Odszedł" not in rows
    assert [r.name for r in table.rows] == ["Bramkarz", "Napastnik", "Stary", "Nowy"]
    assert (rows["Napastnik"].age, rows["Napastnik"].value) == (21, "1.000.000")
    assert rows["Stary"].status == svc.STATUS_LEFT
    assert "2025/26" in rows["Stary"].note
    assert rows["Nowy"].age is None and "nowy zawodnik" in rows["Nowy"].note


def form(**fields):
    base = {
        "label": "2027/28",
        "status_1": "active",
        "position_1": "ST",
        "age_1": "21",
        "ovr_1": "72",
        "value_1": "2.000.000",
        "status_2": "retired",
        "status_3": "left",
        "left_to_3": "8",
        "fee_3": "1.500.000",
        "status_4": "skip",
    }
    return base | fields


def test_process_start_form():
    table = svc.build_start_table(SQUAD, SEASONS)
    new, statuses, errors = svc.process_start_form(form(), table, {8})
    assert errors == []
    assert new == [(1, "2027/28", "ST", 21, 72, 2_000_000, None)]
    assert statuses == [
        (2, "retired", None, "2027/28", None),
        (3, "left", 8, "2026/27", 1_500_000),  # odszedł po swoim ostatnim sezonie
    ]


def test_loan_creates_no_season():
    table = svc.build_start_table(SQUAD, SEASONS)
    sent = form(status_1="loan", left_to_1="8")
    new, statuses, errors = svc.process_start_form(sent, table, {8})
    assert errors == [] and new == []
    assert (1, "loan", 8, "2027/28", None) in statuses
    _, _, errors = svc.process_start_form(form(left_to_3="99"), table, {8})
    assert "klub docelowy" in errors[0]


def test_process_start_form_errors():
    table = svc.build_start_table(SQUAD, SEASONS)
    cases = [
        ({"label": "27/28"}, "Nowy sezon"),
        ({"age_1": ""}, "uzupełnij wiek i OVR"),
        ({"age_1": "60"}, "14-50"),
        ({"ovr_1": "120"}, "0-99"),
        ({"position_1": "GK"}, "bramkarz musi zostać bramkarzem"),
        ({"value_1": "dużo"}, "samymi cyframi"),
        ({"fee_3": "1 mln"}, "kwotę transferu"),
        ({"label": "2026/27"}, "ma już zapisany sezon"),
        ({"status_4": "active"}, "Nowy: uzupełnij"),
    ]
    for change, message in cases:
        _, _, errors = svc.process_start_form(form(**change), table, {8})
        assert message in " ".join(errors), change


def test_nothing_to_save():
    table = svc.build_start_table(SQUAD, SEASONS)
    skip_all = {f"status_{r.player_id}": "skip" for r in table.rows}
    _, _, errors = svc.process_start_form({"label": "2027/28", **skip_all}, table)
    assert "Nie ma nic do zapisania" in errors[0]


ROWS = [
    {
        "season_id": 10,
        "shown_name": "Z",
        "position": "ST",
        "matches": 5,
        "goals": 1,
        "assists": 0,
    },
    {
        "season_id": 11,
        "shown_name": "A",
        "position": "GK",
        "matches": 0,
        "goals": 0,
        "assists": 0,
    },
]


def test_stats_rows_sorted_by_position():
    assert [r["season_id"] for r in svc.sort_stats_rows(ROWS)] == [11, 10]


def test_process_stats_form_saves_only_changes():
    sent = {"matches_10": "5", "goals_10": "1", "assists_10": "0", "matches_11": "3"}
    assert svc.process_stats_form(sent, ROWS) == ([(3, 0, 0, 11)], [])
    _, errors = svc.process_stats_form({"matches_10": "x"}, ROWS)
    assert "liczbami" in errors[0]


def test_manager_club_change_keeps_old_squad_at_old_club():
    clubs = {"2025/26": 10, "2026/27": 10, "2027/28": 20}
    table = svc.build_start_table(
        SQUAD,
        SEASONS,
        club_of=lambda season: clubs.get(season),
        club_names={10: "Lech", 20: "Arsenal"},
    )
    assert table.club_changed
    assert (table.previous_club_id, table.new_club_id) == (10, 20)
    rows = {r.name: r for r in table.rows}
    assert rows["Napastnik"].status == svc.STATUS_LEFT
    assert rows["Napastnik"].left_to_club_id == 10
    assert "zostaje w Lech" in rows["Napastnik"].note
    assert rows["Nowy"].status == svc.STATUS_ACTIVE  # nowy zawodnik to już nowy klub


def test_no_club_change_keeps_squad():
    table = svc.build_start_table(SQUAD, SEASONS, club_of=lambda season: 10)
    assert not table.club_changed
    assert {r.name: r.status for r in table.rows}["Napastnik"] == svc.STATUS_ACTIVE


def test_start_form_with_game_potential():
    squad = [dict(p, potential=80 if p["id"] == 1 else None) for p in SQUAD]
    table = svc.build_start_table(squad, SEASONS)
    assert {r.name: r.potential for r in table.rows}["Napastnik"] == 80
    new, _, errors = svc.process_start_form(form(potential_1="82"), table, {8})
    assert errors == [] and new[0][-1] == 82
    _, _, errors = svc.process_start_form(form(potential_1="60"), table, {8})
    assert "Napastnik: POT nie może być niższy niż OVR." in errors
