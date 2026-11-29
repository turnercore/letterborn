"""python -m penpal.hand setup | render"""

import argparse
import sys
from pathlib import Path

from . import LetterTooLong, LineUnfinished, WeightsMissing, render_letter
from .weights import build


def main():
    parser = argparse.ArgumentParser(prog="python -m penpal.hand")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="fetch the handwriting model and build its weights")
    render = commands.add_parser("render", help="write a text file out by hand")
    render.add_argument("text", help="a UTF-8 text file, or - for standard input")
    render.add_argument("out", type=Path, help="folder for the pages and the PDF")
    render.add_argument("--style", type=int, default=0, help="0 to 12")
    render.add_argument("--bias", type=float, default=0.8, help="0.6 loose to 0.95 tidy")
    render.add_argument("--to", metavar="LINE", nargs="+", help="postal address lines; makes the paper variant")
    render.add_argument("--from", dest="name", help="who a paper letter is from")
    render.add_argument("--place", help="put on the cover and at the top right of a paper letter")
    render.add_argument("--portrait", help="an image file for the cover of a paper letter")
    render.add_argument("--colour", action="store_true", help="a paper letter in colour")
    render.add_argument("--max-pages", type=int, default=2, help="1 to 4")
    render.add_argument("--seed", type=int)
    args = parser.parse_args()

    if args.command == "setup":
        print(build())
        return
    text = sys.stdin.read() if args.text == "-" else Path(args.text).read_text("utf-8")
    try:
        letter = render_letter(
            text, args.out, style=args.style, bias=args.bias,
            variant="paper" if args.to else "plain", recipient=args.to, name=args.name, place=args.place,
            portrait=args.portrait, colour=args.colour, max_pages=args.max_pages, seed=args.seed,
        )
    except (LetterTooLong, LineUnfinished, WeightsMissing, ValueError) as error:
        sys.exit(str(error))
    print(*letter.pages, letter.pdf, sep="\n")


if __name__ == "__main__":
    main()
