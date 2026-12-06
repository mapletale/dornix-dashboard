def test_bundled_selftest_passes(capsys):
    from dornix_dashboard import selftest

    failures = selftest.main()
    output = capsys.readouterr().out
    assert failures == 0, output
