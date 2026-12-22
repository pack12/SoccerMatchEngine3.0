"""The batch runner's results depend only on the seeds."""

from concurrent.futures import ThreadPoolExecutor

from tools.batch import MatchSummary, play_many, report


def test_results_do_not_depend_on_the_number_of_workers():
    with ThreadPoolExecutor(1) as background:  # both at once, to save time
        sharing = background.submit(play_many, 2, first_seed=5, workers=2)
        alone = play_many(2, first_seed=5, workers=1)
        shared = sharing.result()
    assert alone == shared
    assert [m.seed for m in shared] == [5, 6]


def test_report_averages_the_matches():
    totals = {"goals": 2.0, "passes": 100.0, "passes_completed": 80.0}
    more = {"goals": 4.0, "passes": 300.0, "passes_completed": 240.0}
    text = report([MatchSummary(1, (2, 0), totals, 0.5), MatchSummary(2, (2, 2), more, 0.5)])
    assert "2 matches" in text and "3.00" in text and "80%" in text
    assert "50% / 50% / 0%" in text
