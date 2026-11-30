from patrol_agent import main


def test_main(capsys) -> None:
    main()
    out = capsys.readouterr().out
    assert "Hello from patrol-agent!" in out
