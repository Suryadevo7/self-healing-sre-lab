import sys

if len(sys.argv) > 1 and sys.argv[1] == "postmortem":
    from .postmortem import cli

    cli(sys.argv[2:])
else:
    from .app import main

    main()
