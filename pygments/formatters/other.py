"""
    pygments.formatters.other
    ~~~~~~~~~~~~~~~~~~~~~~~~~

    Other formatters: NullFormatter, RawTokenFormatter.

    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""

from pygments.formatter import Formatter
from pygments.util import get_choice_opt
from pygments.token import Token, RawTokenType, RawTokenNamespace
from pygments.console import colorize

__all__ = ['NullFormatter', 'RawTokenFormatter', 'TestcaseFormatter']


class NullFormatter(Formatter):
    """
    Output the text unchanged without any formatting.
    """
    name = 'Text only'
    aliases = ['text', 'null']
    filenames = ['*.txt']

    def format(self, tokensource, outfile):
        enc = self.encoding
        for ttype, value in tokensource:
            if enc:
                outfile.write(value.encode(enc))
            else:
                outfile.write(value)


class RawTokenFormatter(Formatter):
    r"""
    Format tokens as a raw representation for storing token streams.

    The format is ``tokentype<TAB>repr(tokenstring)\n``. The output can later
    be converted to a token stream with the `RawTokenLexer`, described in the
    :doc:`lexer list <lexers>`.

    Only two options are accepted:

    `compress`
        If set to ``'gz'`` or ``'bz2'``, compress the output with the given
        compression algorithm after encoding (default: ``''``).
    `error_color`
        If set to a color name, highlight error tokens using that color.  If
        set but with no value, defaults to ``'red'``.

        .. versionadded:: 0.11

    `token_namespace`
        An optional :class:`~pygments.token.RawTokenNamespace` used when
        writing token streams that contain project-specific custom type
        names read with ``RawTokenLexer(token_namespace=...)``.  Custom
        token types belonging to this namespace are written back with
        their full registered original name, even when several names map
        to the same standard type.  Custom token types belonging to a
        different namespace raise :exc:`ValueError`, even if the two
        namespace mappings are identical.  Standard token types are
        always written using their ordinary ``repr``.  When the option is
        omitted, the historical output behaviour is unchanged and
        namespace-bound custom token types are rejected.

        .. versionadded:: 2.20

    A typical import/round-trip/HTML-preview workflow is::

        from pygments import lex, format
        from pygments.token import RawTokenNamespace, Name
        from pygments.lexers import RawTokenLexer
        from pygments.formatters import RawTokenFormatter, HtmlFormatter

        namespace = RawTokenNamespace({
            'Token.Project.Function': Name.Function,
        })

        # Import a raw token file produced by a project.  Materialize the
        # token list so it can be formatted more than once.
        tokens = list(lex(raw_file_contents,
                          RawTokenLexer(token_namespace=namespace)))

        # Save the tokens back as raw data, preserving the original names.
        raw_again = format(tokens,
                           RawTokenFormatter(token_namespace=namespace))

        # Preview with HTML; the custom tokens are styled like
        # Token.Name.Function (and get title="Name.Function" when
        # debug_token_types is enabled).
        html = format(tokens, HtmlFormatter(debug_token_types=True))

    """
    name = 'Raw tokens'
    aliases = ['raw', 'tokens']
    filenames = ['*.raw']

    unicodeoutput = False

    def __init__(self, **options):
        Formatter.__init__(self, **options)
        # We ignore self.encoding if it is set, since it gets set for lexer
        # and formatter if given with -Oencoding on the command line.
        # The RawTokenFormatter outputs only ASCII. Override here.
        self.encoding = 'ascii'  # let pygments.format() do the right thing
        self.compress = get_choice_opt(options, 'compress',
                                       ['', 'none', 'gz', 'bz2'], '')
        self.token_namespace = options.get('token_namespace')
        if (self.token_namespace is not None and
                not isinstance(self.token_namespace, RawTokenNamespace)):
            raise TypeError(
                'token_namespace must be a pygments.token.RawTokenNamespace '
                'instance or None')
        self.error_color = options.get('error_color', None)
        if self.error_color is True:
            self.error_color = 'red'
        if self.error_color is not None:
            try:
                colorize(self.error_color, '')
            except KeyError:
                raise ValueError(f"Invalid color {self.error_color!r} specified")

    def _check_token_namespace(self, ttype):
        """Reject custom token types that do not belong to this namespace."""
        if isinstance(ttype, RawTokenType):
            if (self.token_namespace is None or
                    ttype.namespace is not self.token_namespace):
                raise ValueError(
                    'Cannot write raw token type %r: it is registered in a '
                    'RawTokenNamespace different from the one configured '
                    'for this RawTokenFormatter' % ttype.raw_name)

    def format(self, tokensource, outfile):
        try:
            outfile.write(b'')
        except TypeError:
            raise TypeError('The raw tokens formatter needs a binary '
                            'output file')
        if self.compress == 'gz':
            import gzip
            outfile = gzip.GzipFile('', 'wb', 9, outfile)

            write = outfile.write
            flush = outfile.close
        elif self.compress == 'bz2':
            import bz2
            compressor = bz2.BZ2Compressor(9)

            def write(text):
                outfile.write(compressor.compress(text))

            def flush():
                outfile.write(compressor.flush())
                outfile.flush()
        else:
            write = outfile.write
            flush = outfile.flush

        if self.error_color:
            for ttype, value in tokensource:
                self._check_token_namespace(ttype)
                line = b"%r\t%r\n" % (ttype, value)
                if ttype is Token.Error:
                    write(colorize(self.error_color, line))
                else:
                    write(line)
        else:
            for ttype, value in tokensource:
                self._check_token_namespace(ttype)
                write(b"%r\t%r\n" % (ttype, value))
        flush()


TESTCASE_BEFORE = '''\
    def testNeedsName(lexer):
        fragment = %r
        tokens = [
'''
TESTCASE_AFTER = '''\
        ]
        assert list(lexer.get_tokens(fragment)) == tokens
'''


class TestcaseFormatter(Formatter):
    """
    Format tokens as appropriate for a new testcase.

    .. versionadded:: 2.0
    """
    name = 'Testcase'
    aliases = ['testcase']

    def __init__(self, **options):
        Formatter.__init__(self, **options)
        if self.encoding is not None and self.encoding != 'utf-8':
            raise ValueError("Only None and utf-8 are allowed encodings.")

    def format(self, tokensource, outfile):
        indentation = ' ' * 12
        rawbuf = []
        outbuf = []
        for ttype, value in tokensource:
            rawbuf.append(value)
            outbuf.append(f'{indentation}({ttype}, {value!r}),\n')

        before = TESTCASE_BEFORE % (''.join(rawbuf),)
        during = ''.join(outbuf)
        after = TESTCASE_AFTER
        if self.encoding is None:
            outfile.write(before + during + after)
        else:
            outfile.write(before.encode('utf-8'))
            outfile.write(during.encode('utf-8'))
            outfile.write(after.encode('utf-8'))
        outfile.flush()
