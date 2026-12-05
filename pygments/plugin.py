"""
    pygments.plugin
    ~~~~~~~~~~~~~~~

    Pygments plugin interface.

    lexer plugins::

        [pygments.lexers]
        yourlexer = yourmodule:YourLexer

    formatter plugins::

        [pygments.formatters]
        yourformatter = yourformatter:YourFormatter
        /.ext = yourformatter:YourFormatter

    As you can see, you can define extensions for the formatter
    with a leading slash.

    syntax plugins::

        [pygments.styles]
        yourstyle = yourstyle:YourStyle

    filter plugin::

        [pygments.filter]
        yourfilter = yourfilter:YourFilter


    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""
import threading
from importlib.metadata import entry_points

from pygments.util import ClassNotFound

LEXER_ENTRY_POINT = 'pygments.lexers'
FORMATTER_ENTRY_POINT = 'pygments.formatters'
STYLE_ENTRY_POINT = 'pygments.styles'
FILTER_ENTRY_POINT = 'pygments.filters'

#: Entry-point groups that a :class:`PluginPolicy` may govern.
POLICY_GROUPS = (LEXER_ENTRY_POINT, FORMATTER_ENTRY_POINT)

#: Prefix used to address an allowed plugin entry point by its entry name.
PLUGIN_NAME_PREFIX = 'plugin:'


def iter_entry_points(group_name):
    groups = entry_points()
    if hasattr(groups, 'select'):
        # New interface in Python 3.10 and newer versions of the
        # importlib_metadata backport.
        return groups.select(group=group_name)
    else:
        # Older interface, deprecated in Python 3.10 and recent
        # importlib_metadata, but we need it in Python 3.8 and 3.9.
        return groups.get(group_name, [])


def find_plugin_lexers():
    for entrypoint in iter_entry_points(LEXER_ENTRY_POINT):
        yield entrypoint.load()


def find_plugin_formatters():
    for entrypoint in iter_entry_points(FORMATTER_ENTRY_POINT):
        yield entrypoint.name, entrypoint.load()


def find_plugin_styles():
    for entrypoint in iter_entry_points(STYLE_ENTRY_POINT):
        yield entrypoint.name, entrypoint.load()


def find_plugin_filters():
    for entrypoint in iter_entry_points(FILTER_ENTRY_POINT):
        yield entrypoint.name, entrypoint.load()


def _default_discover():
    """Discover installed lexer and formatter entry points.

    This is the default ``discover`` callable for :class:`PluginPolicy`;
    it only reads entry-point metadata and never calls ``EntryPoint.load()``.
    """
    discovered = []
    discovered.extend(iter_entry_points(LEXER_ENTRY_POINT))
    discovered.extend(iter_entry_points(FORMATTER_ENTRY_POINT))
    return discovered


def entry_point_record(entrypoint):
    """Return the verbatim five-tuple identifying an entry point.

    The tuple is ``(group, entry name, entry value, distribution name,
    distribution version)``.  Missing distribution metadata is represented
    by an empty string; such a record can never match a valid allowlist
    entry, whose fields are all required to be non-empty strings.
    """
    dist = getattr(entrypoint, 'dist', None)
    dist_name = getattr(dist, 'name', None)
    version = getattr(dist, 'version', None)
    metadata = getattr(dist, 'metadata', None) if dist is not None else None
    if metadata is not None:
        if not isinstance(dist_name, str) or not dist_name:
            dist_name = metadata.get('Name')
        if not isinstance(version, str) or not version:
            version = metadata.get('Version')
    return (
        entrypoint.group,
        entrypoint.name,
        entrypoint.value,
        dist_name if isinstance(dist_name, str) else '',
        version if isinstance(version, str) else '',
    )


def validate_allowed(allowed):
    """Validate an allowlist and return it as an immutable tuple.

    Every entry must be a five-tuple of non-empty strings and its group must
    be one of :data:`POLICY_GROUPS`.  An empty list is valid.  Invalid
    rosters raise :exc:`ValueError`.
    """
    if not isinstance(allowed, list):
        raise ValueError(
            'plugin policy allowed list must be a list of five-tuples '
            '(group, entry name, entry value, distribution name, '
            'distribution version)')
    validated = []
    for index, item in enumerate(allowed):
        if not isinstance(item, tuple) or len(item) != 5:
            raise ValueError(
                f'allowed entry {index} must be a 5-tuple of non-empty '
                'strings')
        group, entry_name, entry_value, dist_name, version = item
        fields = (group, entry_name, entry_value, dist_name, version)
        if not all(isinstance(field, str) and field for field in fields):
            raise ValueError(
                f'allowed entry {index} contains a non-string or empty '
                'field; all five fields must be non-empty strings')
        if group not in POLICY_GROUPS:
            raise ValueError(
                f'allowed entry {index} uses unsupported group {group!r}; '
                f'only {LEXER_ENTRY_POINT!r} and {FORMATTER_ENTRY_POINT!r} '
                'are supported')
        validated.append(item)
    return tuple(validated)


class _PolicyLease:
    """A unique selection made under a :class:`PluginPolicy`.

    The lease remembers the policy revision of the selected
    ``(group, entry name)`` resolution at selection time.  Calling
    :meth:`check` after the plugin has been loaded or used raises
    :exc:`~pygments.util.ClassNotFound` if any later :meth:`PluginPolicy.replace`
    changed the key's unique resolution -- even if the old roster was
    restored in the meantime.
    """

    __slots__ = ('policy', 'key', 'record', 'entry_point', 'revision')

    def __init__(self, policy, key, record, entry_point, revision):
        self.policy = policy
        self.key = key
        self.record = record
        self.entry_point = entry_point
        self.revision = revision

    def check(self):
        """Verify that this selection is still the unique approved one."""
        self.policy._check_lease(self)


class PluginPolicy:
    """Allow only the listed Pygments lexer/formatter plugins to be loaded.

    ``allowed`` is a list of five-tuples
    ``(group, entry_name, entry_value, dist_name, dist_version)``; every
    field is a non-empty string and matches the discovered entry-point
    metadata verbatim.  ``group`` must be ``'pygments.lexers'`` or
    ``'pygments.formatters'``; an empty list permits no plugins.

    ``discover`` is an optional zero-argument callable returning the
    sequence of :class:`~importlib.metadata.EntryPoint` objects to consider.
    The sequence returned at construction time is fixed for the lifetime of
    the policy; when ``discover`` is not given, installed metadata for the
    two supported groups is read.

    Use :meth:`catalog` to list the discovered and allowed five-tuples
    (without loading any entry point), and pass the policy as
    ``plugin_policy=`` to :func:`pygments.lexers.get_lexer_by_name`,
    :func:`pygments.formatters.get_formatter_by_name` or
    :func:`pygments.highlight`.  Names with the ``plugin:`` prefix select
    the unique approved entry for the remainder of the name; other names
    resolve against built-in lexers/formatters only.

    The roster can be swapped atomically with :meth:`replace`.  Replacement
    never blocks on plugin loading or rendering already in progress, but a
    call whose selected entry ceases to be the unique approved one for its
    ``(group, name)`` -- even transiently -- fails with
    :exc:`~pygments.util.ClassNotFound` instead of returning its instance or
    rendered output.  Each policy keeps its own state; policies do not
    affect one another.
    """

    def __init__(self, allowed, *, discover=None):
        self._lock = threading.RLock()
        self._allowed = validate_allowed(allowed)
        self._allowed_set = frozenset(self._allowed)

        if discover is None:
            discover = _default_discover
        # Freeze the discovered EntryPoint sequence at construction time.
        self._discovered = tuple(discover())
        self._records = tuple(entry_point_record(ep) for ep in self._discovered)

        # key -> list of (record, entry_point) pairs in discovery order
        self._by_key = {}
        # record -> first EntryPoint producing that exact five-tuple
        self._entry_point_by_record = {}
        for entrypoint, record in zip(self._discovered, self._records):
            group = record[0]
            if group not in POLICY_GROUPS:
                continue
            key = (group, record[1])
            self._by_key.setdefault(key, []).append((record, entrypoint))
            self._entry_point_by_record.setdefault(record, entrypoint)

        # Per-key monotonic revision, bumped whenever replace() changes the
        # unique resolution of that (group, name) key.
        self._revisions = {}

    def catalog(self):
        """Return the sorted list of discovered and allowed five-tuples.

        No :meth:`EntryPoint.load <importlib.metadata.EntryPoint.load>` is
        called.  If the same ``(group, entry name)`` has more than one
        approved entry, none of its tuples are returned.
        """
        with self._lock:
            catalog = []
            for entries in self._by_key.values():
                approved = {
                    record for record, _entrypoint in entries
                    if record in self._allowed_set
                }
                if len(approved) == 1:
                    catalog.append(next(iter(approved)))
            return sorted(catalog)

    def replace(self, allowed):
        """Atomically replace the allowlist.

        The new roster is validated before any state is touched, so an
        invalid roster leaves the previous one in place and raises
        :exc:`ValueError`.
        """
        new_allowed = validate_allowed(allowed)
        with self._lock:
            old_allowed_set = self._allowed_set
            new_allowed_set = frozenset(new_allowed)
            self._allowed = new_allowed
            self._allowed_set = new_allowed_set
            for key in self._by_key:
                old_signature = self._resolution_signature(key, old_allowed_set)
                new_signature = self._resolution_signature(key, new_allowed_set)
                if old_signature != new_signature:
                    self._revisions[key] = self._revisions.get(key, 0) + 1

    def _resolution_signature(self, key, allowed_set):
        """Describe the approved resolution of *key* under *allowed_set*.

        Returns ``(0, None)`` for no approved entry, ``(1, record)`` for a
        unique approved five-tuple, and ``(2, records)`` when several
        distinct approved tuples share the key.
        """
        approved = [
            record for record, _entrypoint in self._by_key.get(key, ())
            if record in allowed_set
        ]
        distinct = tuple(sorted(set(approved)))
        if len(distinct) == 1:
            return (1, distinct[0])
        if not distinct:
            return (0, None)
        return (2, distinct)

    def _acquire(self, group, entry_name):
        """Select the unique approved EntryPoint for a ``(group, name)``.

        Returns a :class:`_PolicyLease`; raises
        :exc:`~pygments.util.ClassNotFound` when zero or several entries
        match.  This never calls ``EntryPoint.load()``.
        """
        key = (group, entry_name)
        with self._lock:
            signature = self._resolution_signature(key, self._allowed_set)
            if signature[0] != 1:
                raise ClassNotFound(
                    f'no unique allowed plugin entry for group {group!r} '
                    f'and entry name {entry_name!r}')
            record = signature[1]
            entrypoint = self._entry_point_by_record[record]
            return _PolicyLease(
                self, key, record, entrypoint,
                self._revisions.get(key, 0))

    def _check_lease(self, lease):
        with self._lock:
            if self._revisions.get(lease.key, 0) != lease.revision:
                raise ClassNotFound(
                    f'plugin selection {lease.key!r} is no longer the unique '
                    'allowed entry because the policy roster was replaced')
            signature = self._resolution_signature(lease.key, self._allowed_set)
            if signature[0] != 1 or signature[1] != lease.record:
                raise ClassNotFound(
                    f'plugin selection {lease.key!r} is no longer the unique '
                    'allowed entry')
