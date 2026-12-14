"""Native desktop entry point; also dispatches the bundled yt-dlp subprocess."""
import sys
if '--yt-dlp' in sys.argv:
    from yt_dlp import main
    main(sys.argv[sys.argv.index('--yt-dlp')+1:])
else:
    from qt_app import main
    main()
