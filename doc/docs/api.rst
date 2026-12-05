=====================
The full Pygments API
=====================

This page describes the Pygments API.

High-level API
==============

.. module:: pygments

Functions from the :mod:`pygments` module:

.. autofunction:: lex
.. autofunction:: format
.. autofunction:: highlight
.. autofunction:: lex_review


Reviewing invisible direction control characters
================================================

Source code may contain invisible Unicode direction control characters
(U+061C, U+200E..U+200F, U+202A..U+202E and U+2066..U+2069) that change how a
line is displayed without changing its textual content, enabling misleading
"lookalike" code.  :func:`lex_review` lists every occurrence of those
characters together with the original source offset and, when a lexer filter
removes one, the zero-based index of the removing filter:

.. sourcecode:: python

    from pygments import lex_review
    from pygments.lexers import PythonLexer

    lexer = PythonLexer()
    lexer.add_filter('gobble', n=4)
    for offset, label, removed_by in lex_review(source, lexer):
        ...

To render the placeholders as HTML, enable the ``review_controls`` option of
:class:`~pygments.formatters.html.HtmlFormatter`.  Surviving control
characters are then replaced in place by ``[U+XXXX]`` placeholder spans
carrying a ``data-source-offset`` attribute, while characters removed by the
filter chain are emitted after the code as spans carrying
``data-removed-offset`` and ``data-removed-by`` attributes.  Line numbers and
``hl_lines`` keep referring to the original source, so BOM removal, CRLF
normalization, whitespace stripping and tab expansion never shift them:

.. sourcecode:: python

    from pygments import highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import PythonLexer

    html = highlight(source, PythonLexer(),
                     HtmlFormatter(review_controls=True, linenos='inline'))


.. module:: pygments.lexers

Functions from :mod:`pygments.lexers`:

.. autofunction:: get_lexer_by_name
.. autofunction:: get_lexer_for_filename
.. autofunction:: get_lexer_for_mimetype
.. autofunction:: load_lexer_from_file
.. autofunction:: guess_lexer
.. autofunction:: guess_lexer_for_filename
.. autofunction:: get_all_lexers
.. autofunction:: find_lexer_class_by_name
.. autofunction:: find_lexer_class


.. module:: pygments.formatters

Functions from :mod:`pygments.formatters`:

.. autofunction:: get_formatter_by_name
.. autofunction:: get_formatter_for_filename
.. autofunction:: load_formatter_from_file


.. module:: pygments.styles

Functions from :mod:`pygments.styles`:

.. autofunction:: get_style_by_name
.. autofunction:: get_all_styles
.. autodata:: STYLE_MAP

.. module:: pygments.lexer

Lexers
======

The base lexer class from which all lexers are derived is:

.. autoclass:: Lexer
   :members: __init__, add_filter, get_tokens, get_tokens_unprocessed, analyse_text

There are several base class derived from ``Lexer`` you can use to build your lexer from:

.. autoclass:: pygments.lexer.RegexLexer
.. autoclass:: pygments.lexer.ExtendedRegexLexer
.. autoclass:: pygments.lexer.DelegatingLexer


.. module:: pygments.formatter

Formatters
==========

A formatter is derived from this class:


.. autoclass:: Formatter
   :members: __init__, get_style_defs, format


.. module:: pygments.util

Utilities
=========

The :mod:`pygments.util` module has some utility functions usable for processing
command line options. All of the following functions get values from a
dictionary of options. If the value is already in the type expected by the
option, it is returned as-is. Otherwise, if the value is a string, it is first
converted to the expected type if possible.

.. autoexception:: OptionError
.. autofunction:: get_bool_opt
.. autofunction:: get_int_opt
.. autofunction:: get_list_opt
.. autofunction:: get_choice_opt

It also defines an exception:

.. autoexception:: ClassNotFound
