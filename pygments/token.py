"""
    pygments.token
    ~~~~~~~~~~~~~~

    Basic token types and the standard tokens.

    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""

import re


class _TokenType(tuple):
    parent = None

    def split(self):
        buf = []
        node = self
        while node is not None:
            buf.append(node)
            node = node.parent
        buf.reverse()
        return buf

    def __init__(self, *args):
        # no need to call super.__init__
        self.subtypes = set()

    def __contains__(self, val):
        return self is val or (
            type(val) is self.__class__ and
            val[:len(self)] == self
        )

    def __getattr__(self, val):
        if not val or not val[0].isupper():
            return tuple.__getattribute__(self, val)
        new = _TokenType(self + (val,))
        setattr(self, val, new)
        self.subtypes.add(new)
        new.parent = self
        return new

    def __repr__(self):
        return 'Token' + (self and '.' or '') + '.'.join(self)

    def __copy__(self):
        # These instances are supposed to be singletons
        return self

    def __deepcopy__(self, memo):
        # These instances are supposed to be singletons
        return self


Token = _TokenType()

# Special token types
Text = Token.Text
Whitespace = Text.Whitespace
Escape = Token.Escape
Error = Token.Error
# Text that doesn't belong to this lexer (e.g. HTML in PHP)
Other = Token.Other

# Common token types for source code
Keyword = Token.Keyword
Name = Token.Name
Literal = Token.Literal
String = Literal.String
Number = Literal.Number
Punctuation = Token.Punctuation
Operator = Token.Operator
Comment = Token.Comment

# Generic types for non-source code
Generic = Token.Generic

# String and some others are not direct children of Token.
# alias them:
Token.Token = Token
Token.String = String
Token.Number = Number


def is_token_subtype(ttype, other):
    """
    Return True if ``ttype`` is a subtype of ``other``.

    exists for backwards compatibility. use ``ttype in other`` now.
    """
    return ttype in other


def string_to_tokentype(s):
    """
    Convert a string into a token type::

        >>> string_to_token('String.Double')
        Token.Literal.String.Double
        >>> string_to_token('Token.Literal.Number')
        Token.Literal.Number
        >>> string_to_token('')
        Token

    Tokens that are already tokens are returned unchanged:

        >>> string_to_token(String)
        Token.Literal.String
    """
    if isinstance(s, _TokenType):
        return s
    if not s:
        return Token
    node = Token
    for item in s.split('.'):
        node = getattr(node, item)
    return node


# Map standard token types to short names, used in CSS class naming.
# If you add a new item, please be sure to run this file to perform
# a consistency check for duplicate values.
STANDARD_TYPES = {
    Token:                         '',

    Text:                          '',
    Whitespace:                    'w',
    Escape:                        'esc',
    Error:                         'err',
    Other:                         'x',

    Keyword:                       'k',
    Keyword.Constant:              'kc',
    Keyword.Declaration:           'kd',
    Keyword.Namespace:             'kn',
    Keyword.Pseudo:                'kp',
    Keyword.Reserved:              'kr',
    Keyword.Type:                  'kt',

    Name:                          'n',
    Name.Attribute:                'na',
    Name.Builtin:                  'nb',
    Name.Builtin.Pseudo:           'bp',
    Name.Class:                    'nc',
    Name.Constant:                 'no',
    Name.Decorator:                'nd',
    Name.Entity:                   'ni',
    Name.Exception:                'ne',
    Name.Function:                 'nf',
    Name.Function.Magic:           'fm',
    Name.Property:                 'py',
    Name.Label:                    'nl',
    Name.Namespace:                'nn',
    Name.Other:                    'nx',
    Name.Tag:                      'nt',
    Name.Variable:                 'nv',
    Name.Variable.Class:           'vc',
    Name.Variable.Global:          'vg',
    Name.Variable.Instance:        'vi',
    Name.Variable.Magic:           'vm',

    Literal:                       'l',
    Literal.Date:                  'ld',

    String:                        's',
    String.Affix:                  'sa',
    String.Backtick:               'sb',
    String.Char:                   'sc',
    String.Delimiter:              'dl',
    String.Doc:                    'sd',
    String.Double:                 's2',
    String.Escape:                 'se',
    String.Heredoc:                'sh',
    String.Interpol:               'si',
    String.Other:                  'sx',
    String.Regex:                  'sr',
    String.Single:                 's1',
    String.Symbol:                 'ss',

    Number:                        'm',
    Number.Bin:                    'mb',
    Number.Float:                  'mf',
    Number.Hex:                    'mh',
    Number.Integer:                'mi',
    Number.Integer.Long:           'il',
    Number.Oct:                    'mo',

    Operator:                      'o',
    Operator.Word:                 'ow',

    Punctuation:                   'p',
    Punctuation.Marker:            'pm',

    Comment:                       'c',
    Comment.Hashbang:              'ch',
    Comment.Multiline:             'cm',
    Comment.Preproc:               'cp',
    Comment.PreprocFile:           'cpf',
    Comment.Single:                'c1',
    Comment.Special:               'cs',

    Generic:                       'g',
    Generic.Deleted:               'gd',
    Generic.Emph:                  'ge',
    Generic.Error:                 'gr',
    Generic.Heading:               'gh',
    Generic.Inserted:              'gi',
    Generic.Output:                'go',
    Generic.Prompt:                'gp',
    Generic.Strong:                'gs',
    Generic.Subheading:            'gu',
    Generic.EmphStrong:            'ges',
    Generic.Traceback:             'gt',
}


# A full custom raw token type name consists of the literal ``Token.``
# prefix followed by one or more dot-separated segments.  Every segment
# starts with an uppercase ASCII letter; the remaining characters are
# restricted to ASCII letters, digits and underscores.  Note that ``\w``
# is intentionally not used because it matches Unicode word characters.
RAW_TOKEN_NAME_RE = re.compile(
    r'^Token\.[A-Z][A-Za-z0-9_]*'
    r'(?:\.[A-Z][A-Za-z0-9_]*)*$'
)

# Mapping from the canonical ``repr()`` of every standard token type
# (the strings written by RawTokenFormatter) to the existing singleton
# type object.
STANDARD_TYPE_REPRS = {repr(ttype): ttype for ttype in STANDARD_TYPES}


class RawTokenType(_TokenType):
    """
    A token type carrying a project-specific raw token name.

    Instances are created by a :class:`RawTokenNamespace` for names
    registered in its mapping.  They are never attached to the global
    :data:`Token` tree: the tuple contents are the segments of the
    original custom name, so ``repr(ttype)`` is the full registered name
    (e.g. ``Token.ProjectA.Function``).

    Besides the name and the owning namespace, each instance keeps the
    standard token type it was mapped to.  Formatters such as the
    :class:`~pygments.formatters.html.HtmlFormatter` render it exactly like
    that standard type, while the
    :class:`~pygments.formatters.other.RawTokenFormatter` writes the original
    custom name back.
    """

    def __new__(cls, segments, namespace, raw_name, standard_type):
        obj = tuple.__new__(cls, segments)
        obj.namespace = namespace
        obj.raw_name = raw_name
        obj.standard_type = standard_type
        return obj


class RawTokenNamespace:
    """
    A validated mapping of project-specific raw token type names to
    standard token types.

    The ``mapping`` argument is a dictionary whose keys are full custom
    type names as they appear in raw token files (the ``repr()`` of the
    token type, starting with ``Token.``) and whose values are token
    types from :data:`STANDARD_TYPES`.  For example::

        from pygments.token import RawTokenNamespace, Name, Keyword

        namespace = RawTokenNamespace({
            'Token.Acme.Function': Name.Function,
            'Token.Acme.Keyword': Keyword,
        })

    Names must start with ``Token.``; each dot-separated segment after
    that prefix must start with an uppercase ASCII letter and otherwise
    consist only of ASCII letters, digits and underscores.  A name that
    is the ``repr()`` of a standard token type (such as
    ``'Token.Keyword'``) is rejected, as is any name violating the
    naming rules or any target that is not a key of
    :data:`STANDARD_TYPES`; all such problems raise :exc:`ValueError`.
    An empty mapping is valid.

    The mapping is copied while constructing the namespace; mutating the
    dictionary passed to the constructor afterwards does not affect the
    namespace.  The copy is stored in the public :attr:`mapping`
    dictionary; it is the namespace's configuration and should not be
    modified after construction.

    Each project that produces raw token files can have its own
    namespace.  Reading a raw file with
    ``RawTokenLexer(token_namespace=namespace)`` resolves the registered
    custom names to namespace-bound token types without ever creating
    attributes on the global :data:`Token` tree; unknown names and
    malformed records become ``Token.Error`` tokens using the usual bad
    record rules.  The same namespace (and only the same namespace) can
    be passed to ``RawTokenFormatter`` to write the original custom names
    back, even when two names map to the same standard type.  An
    ``HtmlFormatter`` renders the custom tokens with the style and debug
    title of their mapped standard type, so one shared HTML formatter can
    interleave records from different projects and each token is shown
    according to its own namespace mapping.
    """

    def __init__(self, mapping):
        if not isinstance(mapping, dict):
            raise TypeError('RawTokenNamespace expects a dict mapping '
                            'custom type names to STANDARD_TYPES types')
        # Copy into a fresh dict so later mutations of the caller's
        # dictionary (adding, removing or replacing entries) cannot alter
        # this namespace.
        self.mapping = {}
        self._types = {}
        for name, standard_type in mapping.items():
            if not isinstance(name, str) or not RAW_TOKEN_NAME_RE.match(name):
                raise ValueError(
                    f'Invalid raw token type name {name!r}: names must '
                    'start with "Token." and each dot-separated segment '
                    'must begin with an uppercase ASCII letter followed '
                    'only by ASCII letters, digits and underscores')
            if name in STANDARD_TYPE_REPRS:
                raise ValueError(
                    f'Raw token type name {name!r} coincides with the repr '
                    'of a standard token type')
            if standard_type not in STANDARD_TYPES:
                raise ValueError(
                    f'Target for raw token type name {name!r} must be a '
                    'type from pygments.token.STANDARD_TYPES')
            self.mapping[name] = standard_type

    def get_type(self, name):
        """
        Return the :class:`RawTokenType` for the registered ``name``.

        Return ``None`` if ``name`` is not registered in this namespace.
        The returned token type is cached per name and carries the
        mapped standard type.
        """
        try:
            return self._types[name]
        except KeyError:
            standard_type = self.mapping.get(name)
            if standard_type is None:
                return None
            ttype = RawTokenType(
                name[len('Token.'):].split('.'),
                self, name, standard_type)
            self._types[name] = ttype
            return ttype

    def __contains__(self, name):
        return name in self.mapping

    def __repr__(self):
        return f'RawTokenNamespace({self.mapping!r})'
