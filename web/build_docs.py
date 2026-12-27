"""Keep the original python -m web.build_docs command available."""

from docgen.build_docs import main


if __name__ == "__main__":
    main()
