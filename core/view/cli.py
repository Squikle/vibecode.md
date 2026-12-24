"""The commands of view: `kit view`, `kit menu`, `kit ask`, `kit words`. `argv[0]` is the command's own word."""


def main(argv):
    if argv[0] == "ask":
        from view import ask
        return ask.main(argv)
    if argv[0] == "words":
        from view import words
        return words.main(argv)
    if argv[0] == "view":
        from view import show
        return show.main(argv)
    from view import menu
    return menu.main(argv)
