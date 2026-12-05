"""
    Tests for pygments.plugin.PluginPolicy
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    A :class:`~pygments.plugin.PluginPolicy` restricts which Pygments
    entry-point plugins a shared preview service is allowed to load.

    These tests exercise the three intended usage levels with the classes
    and sample files shipped in this repository acting as the "approved
    plugins":

    * :meth:`~pygments.plugin.PluginPolicy.catalog` lists the discovered and
      allowed five-tuples without calling ``EntryPoint.load()``;
    * :func:`pygments.lexers.get_lexer_by_name` and
      :func:`pygments.formatters.get_formatter_by_name` select the unique
      approved entry behind the ``plugin:`` name prefix;
    * :func:`pygments.highlight` renders a repository example
      (``tests/examplefiles/python/switch_case.py``) using policy names.

    Concurrency tests block inside ``EntryPoint.load()`` and inside
    ``Formatter.format()`` to prove that ``replace()`` can proceed while a
    call is in flight and that invalidated selections raise
    :class:`pygments.util.ClassNotFound` instead of returning an instance or
    rendered output.

    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""

import threading
import time
from io import StringIO
from importlib.metadata import EntryPoint
from pathlib import Path
from types import SimpleNamespace

import pytest

import pygments
from pygments.formatters import HtmlFormatter, get_formatter_by_name
from pygments.lexers import PythonLexer, get_lexer_by_name
from pygments.plugin import (
    FORMATTER_ENTRY_POINT,
    LEXER_ENTRY_POINT,
    PluginPolicy,
)
from pygments.util import ClassNotFound

TESTDIR = Path(__file__).resolve().parent
PYTHON_EXAMPLE = TESTDIR / 'examplefiles' / 'python' / 'switch_case.py'

# Synthetic distribution identity attached to the test EntryPoints.  The
# five-tuple match is verbatim, so the allowlist entries use exactly these
# strings.
DIST = SimpleNamespace(name='pygments-repository-example', version='1.0')
PY_LEXER_VALUE = 'pygments.lexers.python:PythonLexer'
HTML_FORMATTER_VALUE = 'pygments.formatters.html:HtmlFormatter'


def make_entry_point(group, name, value, *, dist=DIST, load=None):
    """Build an EntryPoint, optionally with an instrumented ``load()``.

    When *load* is given it is a zero-argument callable used as the
    EntryPoint's ``load`` implementation (for spying or blocking).
    """
    if load is None:
        ep = EntryPoint(name, value, group)
    else:
        class _InstrumentedEntryPoint(EntryPoint):
            def load(self):
                return load()

        ep = _InstrumentedEntryPoint(name, value, group)
    if dist is not None:
        # EntryPoint is immutable through __setattr__; _for() bypasses it.
        ep._for(dist)
    return ep


def make_tuple(group, name, value, *, dist=DIST):
    return (group, name, value, dist.name, dist.version)


class Worker(threading.Thread):
    """Daemon thread capturing a call's result or exception."""

    def __init__(self, target):
        super().__init__(daemon=True)
        self._target = target
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self._target()
        except Exception as exc:  # noqa: BLE001 - reported back to the test
            self.error = exc

    def join_and_check(self, timeout=15):
        self.join(timeout)
        assert not self.is_alive(), 'worker thread did not finish in time'


def wait_for(event, timeout=5):
    assert event.wait(timeout), 'synchronization event was not set in time'


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

def test_catalog_lists_sorted_discovered_and_allowed_tuples_without_loading():
    load_calls = []
    lex_ep = make_entry_point(
        LEXER_ENTRY_POINT, 'repo_python', PY_LEXER_VALUE,
        load=lambda: load_calls.append('lexer') or PythonLexer)
    fmt_ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'repo_html', HTML_FORMATTER_VALUE,
        load=lambda: load_calls.append('formatter') or HtmlFormatter)
    # Discovered but not allowed: must not appear.
    other_ep = make_entry_point(LEXER_ENTRY_POINT, 'not_allowed', 'x:Y')

    lex_tuple = make_tuple(LEXER_ENTRY_POINT, 'repo_python', PY_LEXER_VALUE)
    fmt_tuple = make_tuple(FORMATTER_ENTRY_POINT, 'repo_html',
                            HTML_FORMATTER_VALUE)
    # Allowed but not discovered: must not appear either.
    ghost_tuple = (LEXER_ENTRY_POINT, 'ghost', 'ghost:Ghost',
                  'ghost-distribution', '9.9')

    policy = PluginPolicy(
        [lex_tuple, fmt_tuple, ghost_tuple],
        discover=lambda: iter([lex_ep, fmt_ep, other_ep]))

    catalog = policy.catalog()
    # Sorted lexicographically; the formatters group precedes the lexers.
    assert catalog == [fmt_tuple, lex_tuple]
    assert catalog == sorted(catalog)
    # Catalog must be a fresh list of plain tuples and never load plugins.
    assert isinstance(catalog, list)
    assert all(isinstance(item, tuple) and len(item) == 5 for item in catalog)
    assert load_calls == []


def test_catalog_empty_allowlist():
    ep = make_entry_point(LEXER_ENTRY_POINT, 'demo', PY_LEXER_VALUE)
    policy = PluginPolicy([], discover=lambda: [ep])
    assert policy.catalog() == []


def test_catalog_conflicting_same_group_and_name_lists_neither():
    ep_one = make_entry_point(LEXER_ENTRY_POINT, 'dup', 'example.one:One')
    ep_two = make_entry_point(LEXER_ENTRY_POINT, 'dup', 'example.two:Two')
    ep_solo = make_entry_point(FORMATTER_ENTRY_POINT, 'solo', 'example.f:Solo')
    tuple_one = make_tuple(LEXER_ENTRY_POINT, 'dup', 'example.one:One')
    tuple_two = make_tuple(LEXER_ENTRY_POINT, 'dup', 'example.two:Two')
    tuple_solo = make_tuple(FORMATTER_ENTRY_POINT, 'solo', 'example.f:Solo')

    policy = PluginPolicy(
        [tuple_one, tuple_two, tuple_solo],
        discover=lambda: [ep_one, ep_two, ep_solo])

    # Both approved entries share (pygments.lexers, 'dup'): neither is listed.
    assert policy.catalog() == [tuple_solo]


def test_catalog_matches_all_five_fields_verbatim():
    ep = make_entry_point(LEXER_ENTRY_POINT, 'demo', 'pkg:Demo')
    good = make_tuple(LEXER_ENTRY_POINT, 'demo', 'pkg:Demo')
    wrong_version = good[:4] + ('2.0',)
    wrong_dist = good[:3] + ('other-dist',) + (good[4],)

    policy = PluginPolicy([wrong_version, wrong_dist], discover=lambda: [ep])
    assert policy.catalog() == []

    policy.replace([good])
    assert policy.catalog() == [good]


def test_default_discover_reads_installed_metadata_without_loading():
    # No discover= argument: installed metadata is read at construction.
    policy = PluginPolicy([])
    assert isinstance(policy.catalog(), list)
    assert policy.catalog() == []


def test_discovered_sequence_is_fixed_at_construction():
    first = make_entry_point(LEXER_ENTRY_POINT, 'first', 'pkg:First')
    second = make_entry_point(LEXER_ENTRY_POINT, 'second', 'pkg:Second')
    first_tuple = make_tuple(LEXER_ENTRY_POINT, 'first', 'pkg:First')
    second_tuple = make_tuple(LEXER_ENTRY_POINT, 'second', 'pkg:Second')

    discovered = [first]
    policy = PluginPolicy([first_tuple, second_tuple],
                          discover=lambda: discovered)
    assert policy.catalog() == [first_tuple]

    # Mutating the caller's sequence after construction has no effect: the
    # EntryPoint sequence was fixed when the policy was created.
    discovered.append(second)
    assert policy.catalog() == [first_tuple]

    # catalog() returns a fresh sorted list on every call.
    catalog = policy.catalog()
    assert catalog == [first_tuple]
    assert catalog is not policy.catalog()


# ---------------------------------------------------------------------------
# Validation and replacement
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('bad_allowed', [
    None,
    'pygments.lexers',
    {},
    42,
    [('pygments.unknown', 'a', 'b', 'dist', '1')],
    [('pygments.lexers', '', 'b', 'dist', '1')],
    [('pygments.lexers', 'a', '', 'dist', '1')],
    [('pygments.lexers', 'a', 'b', '', '1')],
    [('pygments.lexers', 'a', 'b', 'dist', '')],
    [('pygments.lexers', 1, 'b', 'dist', '1')],
    [('pygments.lexers', 'a', b'b', 'dist', '1')],
    [('pygments.lexers', 'a', 'b', 'dist')],
    [('pygments.lexers', 'a', 'b', 'dist', '1', 'extra')],
    [['pygments.lexers', 'a', 'b', 'dist', '1']],
])
def test_invalid_allowed_raises_value_error(bad_allowed):
    with pytest.raises(ValueError):
        PluginPolicy(bad_allowed, discover=lambda: [])


def test_replace_validates_and_preserves_old_roster_on_failure():
    ep = make_entry_point(LEXER_ENTRY_POINT, 'demo', PY_LEXER_VALUE,
                          load=lambda: PythonLexer)
    original = make_tuple(LEXER_ENTRY_POINT, 'demo', PY_LEXER_VALUE)
    policy = PluginPolicy([original], discover=lambda: [ep])
    original_catalog = policy.catalog()

    with pytest.raises(ValueError):
        policy.replace([('wrong.group', 'a', 'b', 'd', '1')])
    with pytest.raises(ValueError):
        policy.replace([(LEXER_ENTRY_POINT, 'a', 'b', 'd', '')])
    with pytest.raises(ValueError):
        policy.replace('not a list')

    # The failed replacements left the old roster and catalog untouched.
    assert policy.catalog() == original_catalog
    # The old selection still works.
    assert isinstance(
        get_lexer_by_name('plugin:demo', plugin_policy=policy), PythonLexer)

    # A valid (empty) replacement takes effect in one step.
    policy.replace([])
    assert policy.catalog() == []
    with pytest.raises(ClassNotFound):
        get_lexer_by_name('plugin:demo', plugin_policy=policy)


# ---------------------------------------------------------------------------
# Name lookup
# ---------------------------------------------------------------------------

def test_get_lexer_by_name_plugin_prefix_loads_only_selected_entry():
    load_calls = []
    ep_one = make_entry_point(
        LEXER_ENTRY_POINT, 'repo_python', PY_LEXER_VALUE,
        load=lambda: load_calls.append('one') or PythonLexer)
    ep_two = make_entry_point(
        LEXER_ENTRY_POINT, 'other', 'example:OtherLexer',
        load=lambda: load_calls.append('two') or PythonLexer)
    tuple_one = make_tuple(LEXER_ENTRY_POINT, 'repo_python', PY_LEXER_VALUE)
    tuple_two = make_tuple(LEXER_ENTRY_POINT, 'other', 'example:OtherLexer')
    policy = PluginPolicy([tuple_one, tuple_two],
                          discover=lambda: [ep_one, ep_two])

    lexer = get_lexer_by_name('plugin:repo_python', plugin_policy=policy,
                              stripall=True)

    assert isinstance(lexer, PythonLexer)
    assert lexer.stripall is True
    # Only the selected EntryPoint was loaded.
    assert load_calls == ['one']


def test_get_formatter_by_name_plugin_prefix():
    load_calls = []
    ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'repo_html', HTML_FORMATTER_VALUE,
        load=lambda: load_calls.append('html') or HtmlFormatter)
    allowed = make_tuple(FORMATTER_ENTRY_POINT, 'repo_html',
                         HTML_FORMATTER_VALUE)
    policy = PluginPolicy([allowed], discover=lambda: [ep])

    formatter = get_formatter_by_name('plugin:repo_html',
                                      plugin_policy=policy, nowrap=True)

    assert isinstance(formatter, HtmlFormatter)
    assert formatter.nowrap is True
    assert load_calls == ['html']


def test_plain_names_with_policy_query_builtins_only():
    load_calls = []
    # A policy plugin whose entry name is also 'python'; it must not be used
    # for a plain 'python' name.
    plugin_ep = make_entry_point(
        LEXER_ENTRY_POINT, 'python', PY_LEXER_VALUE,
        load=lambda: load_calls.append('lexer-plugin') or PythonLexer)
    lex_tuple = make_tuple(LEXER_ENTRY_POINT, 'python', PY_LEXER_VALUE)
    fmt_ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'html', HTML_FORMATTER_VALUE,
        load=lambda: load_calls.append('formatter-plugin') or HtmlFormatter)
    fmt_tuple = make_tuple(FORMATTER_ENTRY_POINT, 'html',
                            HTML_FORMATTER_VALUE)
    policy = PluginPolicy([lex_tuple, fmt_tuple],
                           discover=lambda: [plugin_ep, fmt_ep])

    lexer = get_lexer_by_name('python', plugin_policy=policy)
    formatter = get_formatter_by_name('html', plugin_policy=policy)

    assert type(lexer) is PythonLexer
    assert type(formatter) is HtmlFormatter
    assert load_calls == []

    # Unknown plain names fail even though the policy lists plugins.
    with pytest.raises(ClassNotFound):
        get_lexer_by_name('no-such-builtin-lexer', plugin_policy=policy)
    with pytest.raises(ClassNotFound):
        get_formatter_by_name('no-such-builtin-formatter',
                              plugin_policy=policy)
    assert load_calls == []


def test_plugin_name_without_unique_match_raises_class_not_found():
    policy = PluginPolicy([], discover=lambda: [])
    with pytest.raises(ClassNotFound):
        get_lexer_by_name('plugin:anything', plugin_policy=policy)
    with pytest.raises(ClassNotFound):
        get_formatter_by_name('plugin:anything', plugin_policy=policy)
    with pytest.raises(ClassNotFound):
        get_lexer_by_name('plugin:', plugin_policy=policy)


def test_ambiguous_plugin_name_raises_class_not_found():
    ep_one = make_entry_point(LEXER_ENTRY_POINT, 'dup', 'example.one:One')
    ep_two = make_entry_point(LEXER_ENTRY_POINT, 'dup', 'example.two:Two')
    policy = PluginPolicy(
        [make_tuple(LEXER_ENTRY_POINT, 'dup', 'example.one:One'),
         make_tuple(LEXER_ENTRY_POINT, 'dup', 'example.two:Two')],
        discover=lambda: [ep_one, ep_two])

    with pytest.raises(ClassNotFound):
        get_lexer_by_name('plugin:dup', plugin_policy=policy)
    with pytest.raises(ClassNotFound):
        get_formatter_by_name('plugin:dup', plugin_policy=policy)


def test_lookup_without_policy_keeps_historical_behavior():
    assert isinstance(get_lexer_by_name('python'), PythonLexer)
    assert isinstance(get_formatter_by_name('html'), HtmlFormatter)
    with pytest.raises(ClassNotFound):
        get_lexer_by_name('definitely-not-a-lexer-xyz')
    with pytest.raises(ClassNotFound):
        get_formatter_by_name('definitely-not-a-formatter-xyz')


# ---------------------------------------------------------------------------
# High-level highlight, using the repository example file
# ---------------------------------------------------------------------------

def _repository_policy():
    """Policy whose two approved entries are the repo's Python/HTML classes."""
    lex_ep = EntryPoint('repo_python', PY_LEXER_VALUE, LEXER_ENTRY_POINT)
    lex_ep._for(DIST)
    fmt_ep = EntryPoint('repo_html', HTML_FORMATTER_VALUE,
                        FORMATTER_ENTRY_POINT)
    fmt_ep._for(DIST)
    lex_tuple = make_tuple(LEXER_ENTRY_POINT, 'repo_python', PY_LEXER_VALUE)
    fmt_tuple = make_tuple(FORMATTER_ENTRY_POINT, 'repo_html',
                           HTML_FORMATTER_VALUE)
    policy = PluginPolicy([lex_tuple, fmt_tuple],
                          discover=lambda: [lex_ep, fmt_ep])
    return policy, lex_tuple, fmt_tuple


def test_highlight_usage_catalog_lookup_and_render_repository_example():
    source = PYTHON_EXAMPLE.read_text(encoding='utf-8')
    policy, lex_tuple, fmt_tuple = _repository_policy()

    # Directory/catalog usage: exactly the two approved repository entries.
    assert policy.catalog() == [fmt_tuple, lex_tuple]

    # Lookup usage: plugin: names return working instances.
    lexer = get_lexer_by_name('plugin:repo_python', plugin_policy=policy)
    formatter = get_formatter_by_name('plugin:repo_html', plugin_policy=policy)
    assert isinstance(lexer, PythonLexer)
    assert isinstance(formatter, HtmlFormatter)
    assert pygments.highlight(source, lexer, formatter).count('<span') > 0

    # Highlight usage with both names addressed through the policy.
    rendered = pygments.highlight(
        source, 'plugin:repo_python', 'plugin:repo_html',
        plugin_policy=policy)
    expected = pygments.highlight(
        source, get_lexer_by_name('python'), get_formatter_by_name('html'))
    assert rendered == expected
    # The match/case example is tokenized with Pygments keyword spans.
    assert 'class="k"' in rendered
    assert 'match' in rendered
    assert rendered.startswith('<div class="highlight">')

    # Built-in and plugin names may be mixed on either side.
    mixed_lexer_builtin = pygments.highlight(
        source, 'python', 'plugin:repo_html', plugin_policy=policy)
    mixed_formatter_builtin = pygments.highlight(
        source, 'plugin:repo_python', 'html', plugin_policy=policy)
    assert mixed_lexer_builtin == expected
    assert mixed_formatter_builtin == expected


def test_highlight_without_policy_accepts_instances_and_outfile():
    source = 'value = 42\n'
    rendered = pygments.highlight(source, PythonLexer(), HtmlFormatter())
    assert 'highlight' in rendered and '42' in rendered

    outfile = StringIO()
    pygments.highlight(source, PythonLexer(), HtmlFormatter(), outfile)
    assert 'highlight' in outfile.getvalue()


def test_highlight_policy_rejects_non_string_names_and_non_none_outfile():
    policy = PluginPolicy([], discover=lambda: [])
    source = 'x = 1\n'

    with pytest.raises(ValueError):
        pygments.highlight(source, PythonLexer(), 'html',
                           plugin_policy=policy)
    with pytest.raises(ValueError):
        pygments.highlight(source, 'python', HtmlFormatter(),
                           plugin_policy=policy)
    with pytest.raises(ValueError):
        pygments.highlight(source, 'python', 'html', StringIO(),
                           plugin_policy=policy)
    # Positional outfile plus keyword policy is the same rule.
    with pytest.raises(ValueError):
        pygments.highlight(source, 'python', 'html', object(), policy)

    # Unresolvable names are a lookup failure (ClassNotFound is a ValueError
    # subclass, but the spec requires the specific exception type).
    with pytest.raises(ClassNotFound):
        pygments.highlight(source, 'plugin:missing', 'html',
                           plugin_policy=policy)
    with pytest.raises(ClassNotFound):
        pygments.highlight(source, 'python', 'plugin:missing',
                           plugin_policy=policy)


def test_highlight_failed_unique_resolution_loads_no_plugin():
    formatter_loads = []
    fmt_ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'ok_html', HTML_FORMATTER_VALUE,
        load=lambda: formatter_loads.append(1) or HtmlFormatter)
    dup_one = make_entry_point(LEXER_ENTRY_POINT, 'dup', 'example.one:One')
    dup_two = make_entry_point(LEXER_ENTRY_POINT, 'dup', 'example.two:Two')

    ok_tuple = make_tuple(FORMATTER_ENTRY_POINT, 'ok_html',
                          HTML_FORMATTER_VALUE)
    dup_one_tuple = make_tuple(LEXER_ENTRY_POINT, 'dup', 'example.one:One')
    dup_two_tuple = make_tuple(LEXER_ENTRY_POINT, 'dup', 'example.two:Two')
    policy = PluginPolicy(
        [ok_tuple, dup_one_tuple, dup_two_tuple],
        discover=lambda: [fmt_ep, dup_one, dup_two])

    with pytest.raises(ClassNotFound):
        pygments.highlight('code', 'plugin:dup', 'plugin:ok_html',
                           plugin_policy=policy)
    assert formatter_loads == []

    with pytest.raises(ClassNotFound):
        pygments.highlight('code', 'plugin:missing', 'plugin:ok_html',
                           plugin_policy=policy)
    assert formatter_loads == []


# ---------------------------------------------------------------------------
# Concurrency: replacement during blocked loading / rendering
# ---------------------------------------------------------------------------

def _blocking_lexer_entry_point(*, started, release, name='blocklex',
                                 value='block:BlockedLexer'):
    def load():
        started.set()
        assert release.wait(15), 'blocked plugin load was never released'
        return PythonLexer

    return make_entry_point(LEXER_ENTRY_POINT, name, value, load=load)


def _blocking_formatter_class(*, started, release):
    class BlockingHtmlFormatter(HtmlFormatter):
        def format(self, tokens, outfile):
            started.set()
            assert release.wait(15), 'blocked formatter was never released'
            return super().format(tokens, outfile)

    return BlockingHtmlFormatter


def test_replace_during_plugin_load_invalidates_lookup():
    started = threading.Event()
    release = threading.Event()
    ep = _blocking_lexer_entry_point(started=started, release=release)
    selected = make_tuple(LEXER_ENTRY_POINT, 'blocklex', 'block:BlockedLexer')
    replacement = make_tuple(LEXER_ENTRY_POINT, 'blocklex', 'block:Replaced')
    policy = PluginPolicy([selected], discover=lambda: [ep])

    worker = Worker(
        lambda: get_lexer_by_name('plugin:blocklex', plugin_policy=policy))
    worker.start()
    wait_for(started)

    # replace() must not wait for the blocked EntryPoint.load() to return.
    begin = time.monotonic()
    policy.replace([replacement])
    assert time.monotonic() - begin < 2.0

    release.set()
    worker.join_and_check()

    assert worker.result is None
    assert isinstance(worker.error, ClassNotFound)


def test_replace_away_and_restore_during_load_still_invalidates():
    started = threading.Event()
    release = threading.Event()
    ep = _blocking_lexer_entry_point(started=started, release=release)
    selected = make_tuple(LEXER_ENTRY_POINT, 'blocklex', 'block:BlockedLexer')
    policy = PluginPolicy([selected], discover=lambda: [ep])

    worker = Worker(
        lambda: get_lexer_by_name('plugin:blocklex', plugin_policy=policy))
    worker.start()
    wait_for(started)

    policy.replace([])
    policy.replace([selected])  # restore the original roster
    release.set()
    worker.join_and_check()

    assert worker.result is None
    assert isinstance(worker.error, ClassNotFound)


def test_replace_equal_roster_during_load_allows_completed_lookup():
    started = threading.Event()
    release = threading.Event()
    ep = _blocking_lexer_entry_point(started=started, release=release)
    selected = make_tuple(LEXER_ENTRY_POINT, 'blocklex', 'block:BlockedLexer')
    policy = PluginPolicy([selected], discover=lambda: [ep])

    worker = Worker(
        lambda: get_lexer_by_name('plugin:blocklex', plugin_policy=policy,
                                  stripall=True))
    worker.start()
    wait_for(started)

    # A fresh list with the same five-tuple resolves the same unique entry.
    policy.replace([selected])
    release.set()
    worker.join_and_check()

    assert worker.error is None, worker.error
    assert isinstance(worker.result, PythonLexer)
    assert worker.result.stripall is True


def test_replace_unrelated_key_during_load_allows_completed_lookup():
    started = threading.Event()
    release = threading.Event()
    blocked_ep = _blocking_lexer_entry_point(started=started, release=release)
    other_ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'otherfmt', 'example:OtherFormatter',
        load=lambda: HtmlFormatter)
    selected = make_tuple(LEXER_ENTRY_POINT, 'blocklex', 'block:BlockedLexer')
    other = make_tuple(FORMATTER_ENTRY_POINT, 'otherfmt',
                       'example:OtherFormatter')
    policy = PluginPolicy([selected, other],
                          discover=lambda: [blocked_ep, other_ep])

    worker = Worker(
        lambda: get_lexer_by_name('plugin:blocklex', plugin_policy=policy))
    worker.start()
    wait_for(started)

    # Dropping an unrelated approved key does not affect this selection.
    policy.replace([selected])
    release.set()
    worker.join_and_check()

    assert worker.error is None, worker.error
    assert isinstance(worker.result, PythonLexer)


def test_failed_replace_during_blocked_load_keeps_inflight_call_alive():
    started = threading.Event()
    release = threading.Event()
    ep = _blocking_lexer_entry_point(started=started, release=release)
    selected = make_tuple(LEXER_ENTRY_POINT, 'blocklex', 'block:BlockedLexer')
    policy = PluginPolicy([selected], discover=lambda: [ep])

    worker = Worker(
        lambda: get_lexer_by_name('plugin:blocklex', plugin_policy=policy))
    worker.start()
    wait_for(started)

    # An invalid replacement is rejected without touching the roster.
    with pytest.raises(ValueError):
        policy.replace([(LEXER_ENTRY_POINT, 'blocklex', 'block:Bad',
                         'dist', '')])
    assert policy.catalog() == [selected]

    release.set()
    worker.join_and_check()

    assert worker.error is None, worker.error
    assert isinstance(worker.result, PythonLexer)


def test_replace_during_formatting_invalidates_highlight_result():
    started = threading.Event()
    release = threading.Event()
    formatter_cls = _blocking_formatter_class(started=started,
                                               release=release)
    ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'blockfmt', 'block:BlockingHtmlFormatter',
        load=lambda: formatter_cls)
    selected = make_tuple(FORMATTER_ENTRY_POINT, 'blockfmt',
                          'block:BlockingHtmlFormatter')
    policy = PluginPolicy([selected], discover=lambda: [ep])
    source = PYTHON_EXAMPLE.read_text(encoding='utf-8')

    worker = Worker(lambda: pygments.highlight(
        source, 'python', 'plugin:blockfmt', plugin_policy=policy))
    worker.start()
    wait_for(started)

    begin = time.monotonic()
    policy.replace([])
    assert time.monotonic() - begin < 2.0

    release.set()
    worker.join_and_check()

    # The rendered result must not be returned after mid-flight invalidation.
    assert worker.result is None
    assert isinstance(worker.error, ClassNotFound)


def test_replace_equal_roster_during_formatting_returns_rendered_output():
    started = threading.Event()
    release = threading.Event()
    formatter_cls = _blocking_formatter_class(started=started,
                                               release=release)
    ep = make_entry_point(
        FORMATTER_ENTRY_POINT, 'blockfmt', 'block:BlockingHtmlFormatter',
        load=lambda: formatter_cls)
    selected = make_tuple(FORMATTER_ENTRY_POINT, 'blockfmt',
                          'block:BlockingHtmlFormatter')
    policy = PluginPolicy([selected], discover=lambda: [ep])
    source = PYTHON_EXAMPLE.read_text(encoding='utf-8')

    worker = Worker(lambda: pygments.highlight(
        source, 'python', 'plugin:blockfmt', plugin_policy=policy))
    worker.start()
    wait_for(started)

    policy.replace([selected])
    release.set()
    worker.join_and_check()

    assert worker.error is None, worker.error
    rendered = worker.result
    assert isinstance(rendered, str)
    assert 'class="k"' in rendered


def test_policies_are_independent():
    ep_a = make_entry_point(LEXER_ENTRY_POINT, 'name_a', 'example:A',
                            load=lambda: PythonLexer)
    ep_b = make_entry_point(LEXER_ENTRY_POINT, 'name_b', 'example:B',
                            load=lambda: PythonLexer)
    tuple_a = make_tuple(LEXER_ENTRY_POINT, 'name_a', 'example:A')
    tuple_b = make_tuple(LEXER_ENTRY_POINT, 'name_b', 'example:B')

    policy_a = PluginPolicy([tuple_a], discover=lambda: [ep_a, ep_b])
    policy_b = PluginPolicy([tuple_b], discover=lambda: [ep_a, ep_b])

    assert [item[1] for item in policy_a.catalog()] == ['name_a']
    assert [item[1] for item in policy_b.catalog()] == ['name_b']

    policy_a.replace([])
    assert policy_a.catalog() == []
    assert policy_b.catalog() == [tuple_b]

    assert isinstance(
        get_lexer_by_name('plugin:name_b', plugin_policy=policy_b),
        PythonLexer)
    with pytest.raises(ClassNotFound):
        get_lexer_by_name('plugin:name_a', plugin_policy=policy_a)


def test_concurrent_replace_and_lookups_only_return_instances_or_not_found():
    ep = make_entry_point(LEXER_ENTRY_POINT, 'stable', PY_LEXER_VALUE,
                          load=lambda: PythonLexer)
    selected = make_tuple(LEXER_ENTRY_POINT, 'stable', PY_LEXER_VALUE)
    policy = PluginPolicy([selected], discover=lambda: [ep])
    stop = threading.Event()
    unexpected = []
    successes = []

    def reader():
        while not stop.is_set():
            try:
                lexer = get_lexer_by_name('plugin:stable',
                                         plugin_policy=policy)
                successes.append(lexer)
                assert isinstance(lexer, PythonLexer)
            except ClassNotFound:
                pass
            except Exception as exc:  # noqa: BLE001
                unexpected.append(exc)

    def writer():
        toggle = False
        while not stop.is_set():
            toggle = not toggle
            policy.replace([selected] if toggle else [])

    readers = [threading.Thread(target=reader, daemon=True)
               for _ in range(6)]
    writer_thread = threading.Thread(target=writer, daemon=True)
    for thread in readers:
        thread.start()
    writer_thread.start()

    time.sleep(2.0)
    stop.set()
    writer_thread.join(10)
    for thread in readers:
        thread.join(10)
        assert not thread.is_alive()

    assert not unexpected, unexpected
    # At least some successful lookups occurred with the roster present.
    assert successes
