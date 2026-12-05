"""
    Pygments
    ~~~~~~~~

    Pygments is a syntax highlighting package written in Python.

    It is a generic syntax highlighter for general use in all kinds of software
    such as forum systems, wikis or other applications that need to prettify
    source code. Highlights are:

    * a wide range of common languages and markup formats is supported
    * special attention is paid to details, increasing quality by a fair amount
    * support for new languages and formats are added easily
    * a number of output formats, presently HTML, LaTeX, RTF, SVG, all image
      formats that PIL supports, and ANSI sequences
    * it is usable as a command-line tool and as a library
    * ... and it highlights even Brainfuck!

    The `Pygments master branch`_ is installable with ``easy_install Pygments==dev``.

    .. _Pygments master branch:
       https://github.com/pygments/pygments/archive/master.zip#egg=Pygments-dev

    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""
from io import StringIO, BytesIO

from pygments.plugin import PluginPolicy

__version__ = '2.19.2'
__docformat__ = 'restructuredtext'

__all__ = ['lex', 'format', 'highlight', 'lex_review', 'PluginPolicy']


def lex(code, lexer):
    """
    Lex `code` with the `lexer` (must be a `Lexer` instance)
    and return an iterable of tokens. Currently, this only calls
    `lexer.get_tokens()`.
    """
    try:
        return lexer.get_tokens(code)
    except TypeError:
        # Heuristic to catch a common mistake.
        from pygments.lexer import RegexLexer
        if isinstance(lexer, type) and issubclass(lexer, RegexLexer):
            raise TypeError('lex() argument must be a lexer instance, '
                            'not a class')
        raise


def lex_review(code, lexer):
    """
    Locate invisible direction control characters in `code` and report which
    filter of the `lexer`'s filter chain removes them.

    See :func:`pygments.review.lex_review` for the full documentation.
    """
    from pygments.review import lex_review as _lex_review
    return _lex_review(code, lexer)


def format(tokens, formatter, outfile=None):  # pylint: disable=redefined-builtin
    """
    Format ``tokens`` (an iterable of tokens) with the formatter ``formatter``
    (a `Formatter` instance).

    If ``outfile`` is given and a valid file object (an object with a
    ``write`` method), the result will be written to it, otherwise it
    is returned as a string.
    """
    try:
        if not outfile:
            realoutfile = getattr(formatter, 'encoding', None) and BytesIO() or StringIO()
            formatter.format(tokens, realoutfile)
            return realoutfile.getvalue()
        else:
            formatter.format(tokens, outfile)
    except TypeError:
        # Heuristic to catch a common mistake.
        from pygments.formatter import Formatter
        if isinstance(formatter, type) and issubclass(formatter, Formatter):
            raise TypeError('format() argument must be a formatter instance, '
                            'not a class')
        raise


def highlight(code, lexer, formatter, outfile=None, plugin_policy=None):
    """
    This is the most high-level highlighting function. It combines `lex` and
    `format` in one function.

    When *plugin_policy* is a :class:`~pygments.plugin.PluginPolicy`, both
    *lexer* and *formatter* must be names (strings) and *outfile* must be
    ``None``; non-string names or a non-``None`` outfile raise
    :exc:`ValueError`.  Names with the ``plugin:`` prefix select the unique
    approved plugin entry of the policy, while other names use built-in
    lexers/formatters.  Both selections are resolved before any plugin is
    loaded; if either name has no unique match, no plugin is loaded and
    :exc:`~pygments.util.ClassNotFound` is raised.  A policy replacement
    that invalidates a selection while loading or rendering causes
    :exc:`~pygments.util.ClassNotFound` instead of a result.  Without
    *plugin_policy*, the historical behavior is unchanged.
    """
    if plugin_policy is not None and isinstance(plugin_policy, PluginPolicy):
        return _highlight_with_plugin_policy(
            code, lexer, formatter, outfile, plugin_policy)

    if getattr(formatter, 'review_controls', False):
        # Review rendering needs the original source offsets, so it cannot be
        # expressed as a plain lex()/format() pair.
        from pygments.review import highlight_review
        return highlight_review(code, lexer, formatter, outfile)
    return format(lex(code, lexer), formatter, outfile)


def _highlight_with_plugin_policy(code, lexer_name, formatter_name,
                                  outfile, policy):
    """Policy-backed :func:`highlight` implementation.

    Resolves both name selections first (without loading plugin entry
    points), then loads and runs them while keeping the selection leases
    alive across lexing and formatting so that a concurrent
    :meth:`~pygments.plugin.PluginPolicy.replace` invalidating a selection
    is detected before the rendered result is returned.
    """
    if not isinstance(lexer_name, str) or not isinstance(formatter_name, str) \
            or outfile is not None:
        raise ValueError(
            'highlight() with a plugin policy requires string lexer and '
            'formatter names and outfile=None')

    from pygments.lexers import _resolve_policy_lexer
    from pygments.formatters import _resolve_policy_formatter

    # Resolve both sides before loading any plugin: a failed unique match
    # on either name must not load the other side's plugin.
    lex_kind, lex_selection = _resolve_policy_lexer(lexer_name, policy)
    fmt_kind, fmt_selection = _resolve_policy_formatter(formatter_name, policy)

    if lex_kind == 'plugin':
        lexer_cls = lex_selection.entry_point.load()
        lex_selection.check()
        lexer = lexer_cls()
        lex_selection.check()
    else:
        lexer = lex_selection()

    if fmt_kind == 'plugin':
        formatter_cls = fmt_selection.entry_point.load()
        fmt_selection.check()
        formatter = formatter_cls()
        fmt_selection.check()
    else:
        formatter = fmt_selection()

    tokens = lex(code, lexer)
    rendered = format(tokens, formatter, None)

    # The policy may have been replaced while the plugin was loading or
    # while the formatter rendered; re-validate before handing back output.
    if fmt_kind == 'plugin':
        fmt_selection.check()
    if lex_kind == 'plugin':
        lex_selection.check()
    return rendered
