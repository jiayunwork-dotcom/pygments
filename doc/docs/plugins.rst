=======
Plugins
=======

If you want to extend Pygments without hacking the sources, you can use
package `entry points`_ to add new lexers, formatters, styles or filters
as if they were in the Pygments core.

.. _entry points: https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/

The idea is to create a Python package, declare how extends Pygments,
and install it.

This will allow you to use your custom lexers/... with the
``pygmentize`` command. They will also be found by the lookup functions
(``lexers.get_lexer_by_name`` et al.), which makes them available to
tools such as Sphinx, mkdocs, ...


Defining plugins through entry points
=====================================

We have created a repository with a project template for defining your
own plugins.  It is available at

https://github.com/pygments/pygments-plugin-scaffolding


Restricting plugin loading with ``PluginPolicy``
================================================

A shared service (for example a web preview that renders untrusted code)
may want to load only a known, audited set of plugins instead of every
entry point installed in the environment.  :class:`pygments.plugin.PluginPolicy`
implements an explicit allowlist for the ``pygments.lexers`` and
``pygments.formatters`` entry-point groups.

An allowlist entry is a five-tuple

``(group, entry_name, entry_value, distribution_name, distribution_version)``

whose five fields are all non-empty strings matched verbatim against the
discovered :class:`importlib.metadata.EntryPoint` metadata.  The group
must be ``'pygments.lexers'`` or ``'pygments.formatters'``; an empty list
allows no plugins.  The sequence of entry points returned by the optional
``discover`` callable is fixed when the policy is constructed; if it is
omitted, installed metadata is read.

.. sourcecode:: python

    from pygments.plugin import PluginPolicy

    allowed = [
        ('pygments.lexers', 'example',
         'example_pkg.lexers:ExampleLexer', 'example-dist', '1.2.3'),
        ('pygments.formatters', 'example',
         'example_pkg.formatters:ExampleFormatter', 'example-dist', '1.2.3'),
    ]
    policy = PluginPolicy(allowed)          # reads installed metadata

    # Catalog: discovered AND allowed five-tuples, sorted.  EntryPoint.load()
    # is never called.  If the same (group, entry name) has several approved
    # entries, none of them are listed.
    for entry in policy.catalog():
        print(entry)

The same policy can be injected into the lookup functions.  A name with
the ``plugin:`` prefix selects the *unique* approved entry for the
remaining entry name, and only that entry point is loaded; any other name
is resolved against the built-in lexers/formatters only.

.. sourcecode:: python

    from pygments.lexers import get_lexer_by_name
    from pygments.formatters import get_formatter_by_name

    lexer = get_lexer_by_name('plugin:example', plugin_policy=policy)
    formatter = get_formatter_by_name('plugin:example', plugin_policy=policy)
    builtin = get_lexer_by_name('python', plugin_policy=policy)  # built-in

The high-level :func:`pygments.highlight` accepts the policy as well; in
that mode both ``lexer`` and ``formatter`` must be names (strings) and
``outfile`` must be ``None``.  Both names are resolved before any plugin is
loaded, so a missing or ambiguous match loads no plugin at all and raises
:class:`pygments.util.ClassNotFound`.

.. sourcecode:: python

    from pygments import highlight

    html = highlight(
        source_code,
        'plugin:example',
        'plugin:example',
        plugin_policy=policy,
    )

The roster may be replaced atomically with :meth:`~pygments.plugin.PluginPolicy.replace`;
an invalid roster (bad shape, empty field or unsupported group) raises
:exc:`ValueError` and leaves the previous roster in place.  Replacement
never waits for a plugin load or a render already in progress.  If a
replacement makes the entry selected by an in-flight call cease to be the
unique approved entry for its ``(group, name)`` -- even if the old roster
is restored afterwards -- that call raises :class:`~pygments.util.ClassNotFound`
instead of returning its instance or rendered output.  Calls whose
selection stays uniquely approved complete normally, and separate
``PluginPolicy`` instances are fully independent.


Extending The Core
==================

If you have written a Pygments plugin that is open source, please inform us
about that. There is a high chance that we'll add it to the Pygments
distribution.
