"""
    Review mode tests (direction control character handling)
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Covers :func:`pygments.lex_review` and the ``review_controls`` option of
    :class:`pygments.formatters.html.HtmlFormatter`.

    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""

import pytest

from pygments import highlight, lex_review
from pygments.filters import (CodeTagFilter, GobbleFilter, KeywordCaseFilter,
                              TokenMergeFilter)
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer
from pygments.review import (REVIEW_CONTROL_CHARACTERS, review_label,
                             review_tokens, source_line_of)

LRM = '\u200e'
RLM = '\u200f'
ALM = '\u061c'
RLO = '\u202e'
PDI = '\u2069'

ALL_CONTROL_POINTS = (
    [0x061C]
    + list(range(0x200E, 0x2010))
    + list(range(0x202A, 0x202F))
    + list(range(0x2066, 0x206A))
)


# ---------------------------------------------------------------------------
# lex_review: argument and filter-chain validation
# ---------------------------------------------------------------------------

class TestValidation:

    def test_code_must_be_str(self):
        with pytest.raises(ValueError):
            lex_review(b'x = 1\n', PythonLexer())
        with pytest.raises(ValueError):
            lex_review(123, PythonLexer())

    def test_lexer_must_be_pythonlexer_instance(self):
        class MyPythonLexer(PythonLexer):
            pass

        with pytest.raises(ValueError):
            lex_review('x\n', MyPythonLexer())
        with pytest.raises(ValueError):
            lex_review('x\n', PythonLexer)  # class, not instance

    def test_unsupported_filter_rejected(self):
        lexer = PythonLexer()
        lexer.add_filter(CodeTagFilter())
        with pytest.raises(ValueError):
            lex_review('# TODO\n', lexer)

        lexer = PythonLexer()
        lexer.add_filter(KeywordCaseFilter())
        with pytest.raises(ValueError):
            lex_review('x\n', lexer)

    def test_gobble_negative_n_rejected(self):
        lexer = PythonLexer()
        gobble = GobbleFilter(n=1)
        gobble.n = -1
        lexer.add_filter(gobble)
        with pytest.raises(ValueError):
            lex_review('x\n', lexer)

    def test_gobble_bool_n_rejected(self):
        lexer = PythonLexer()
        gobble = GobbleFilter(n=1)
        gobble.n = True  # bool is an int subclass but not a valid count
        lexer.add_filter(gobble)
        with pytest.raises(ValueError):
            lex_review('x\n', lexer)

    def test_gobble_zero_and_tokenmerge_accepted(self):
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=0))
        lexer.add_filter(TokenMergeFilter())
        # must not raise
        assert lex_review('x = 1\n', lexer) == []

    def test_empty_filter_chain(self):
        assert lex_review('x = 1\n', PythonLexer()) == []


# ---------------------------------------------------------------------------
# lex_review: detection and offsets
# ---------------------------------------------------------------------------

class TestDetection:

    def test_all_control_points_found_with_endpoints(self):
        code = ''.join(chr(cp) for cp in ALL_CONTROL_POINTS) + 'x\n'
        entries = lex_review(code, PythonLexer())
        assert [e[0] for e in entries] == list(range(len(ALL_CONTROL_POINTS)))
        assert len(entries) == len(ALL_CONTROL_POINTS)
        assert entries[0] == (0, '[U+061C]', None)
        assert entries[3] == (3, '[U+202A]', None)
        assert entries[7] == (7, '[U+202E]', None)
        assert entries[8] == (8, '[U+2066]', None)
        assert entries[-1] == (11, '[U+2069]', None)

    def test_label_format_uppercase_hex(self):
        assert review_label(0x061C) == '[U+061C]'
        assert review_label(0x2069) == '[U+2069]'
        for cp in ALL_CONTROL_POINTS:
            assert review_label(cp) == '[U+%04X]' % cp

    def test_offsets_are_zero_based_and_source_ordered(self):
        code = 'ab' + LRM + 'cd' + RLM + '\n'
        entries = lex_review(code, PythonLexer())
        assert entries == [(2, '[U+200E]', None), (5, '[U+200F]', None)]

    def test_adjacent_same_codepoint_distinguished(self):
        code = LRM + LRM + 'x = 1\n'
        entries = lex_review(code, PythonLexer())
        assert [(e[0], e[1]) for e in entries] == [
            (0, '[U+200E]'), (1, '[U+200E]')]

    def test_bom_crlf_stripping_and_tabs_keep_original_offsets(self):
        # BOM(0) tab(1) x(2) space(3) =(4) space(5) LRM(6) ...
        code = '\ufeff\tx = ' + LRM + '1\r\n'
        entries = lex_review(code, PythonLexer(tabsize=4))
        assert entries == [(6, '[U+200E]', None)]

        # CRLF: the second line marker offset counts the CR and LF separately
        code2 = 'a = 1\r\n' + LRM + 'b\r\n'
        entries2 = lex_review(code2, PythonLexer())
        assert entries2 == [(7, '[U+200E]', None)]

        # stripnl removes leading newlines but not the marker's source offset
        code3 = '\n\n' + LRM + 'x\n'
        entries3 = lex_review(code3, PythonLexer())
        assert entries3 == [(2, '[U+200E]', None)]

        # stripall does not strip the non-whitespace control character
        code4 = '   ' + LRM + 'x\n'
        entries4 = lex_review(code4, PythonLexer(stripall=True))
        assert entries4 == [(3, '[U+200E]', None)]


# ---------------------------------------------------------------------------
# lex_review: filter-chain removal tracking
# ---------------------------------------------------------------------------

class TestRemoval:

    def test_gobble_removes_leading_marker(self):
        code = LRM + 'x = 1\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=1))
        assert lex_review(code, lexer) == [(0, '[U+200E]', 0)]

    def test_adjacent_markers_one_removed_one_kept(self):
        code = LRM + LRM + 'x = 1\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=1))
        assert lex_review(code, lexer) == [
            (0, '[U+200E]', 0), (1, '[U+200E]', None)]

    def test_chain_index_counts_tokenmerge_position(self):
        code = LRM + 'x\n'
        lexer = PythonLexer()
        lexer.add_filter(TokenMergeFilter())   # index 0, never deletes
        lexer.add_filter(GobbleFilter(n=1))    # index 1, deletes the marker
        assert lex_review(code, lexer) == [(0, '[U+200E]', 1)]

    def test_filters_repeatable_and_reorderable(self):
        code = '   ' + LRM + 'x\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=2))    # index 0: eats two spaces
        lexer.add_filter(TokenMergeFilter())   # index 1
        lexer.add_filter(GobbleFilter(n=2))    # index 2: eats space + marker
        entries = lex_review(code, lexer)
        assert entries == [(3, '[U+200E]', 2)]

    def test_same_instance_twice_counts_each_occurrence(self):
        code = '   ' + LRM + 'x\n'
        gobble = GobbleFilter(n=2)
        lexer = PythonLexer()
        lexer.add_filter(gobble)               # index 0
        lexer.add_filter(gobble)               # index 1, same object
        entries = lex_review(code, lexer)
        # two filters eat 4 chars total: 3 spaces then the marker
        assert entries == [(3, '[U+200E]', 1)]

    def test_matched_real_filter_chain_text_and_offsets(self):
        # Whatever the chain composition, the surviving token text must match
        # the real filter pipeline and offsets must stay consistent.
        code = 'x = ' + LRM + '1\n\t' + RLM + 'y\n'
        chains = [
            [],
            [GobbleFilter(n=0)],
            [TokenMergeFilter()],
            [GobbleFilter(n=1), TokenMergeFilter()],
            [TokenMergeFilter(), GobbleFilter(n=2)],
            [GobbleFilter(n=1), TokenMergeFilter(), GobbleFilter(n=1)],
        ]
        for chain in chains:
            lexer = PythonLexer()
            for filter_ in chain:
                lexer.add_filter(filter_)
            entries, surviving, removed = review_tokens(code, lexer)

            real_lexer = PythonLexer()
            for filter_ in chain:
                real_lexer.add_filter(type(filter_)(**filter_.options))
            real_text = ''.join(v for _t, v in real_lexer.get_tokens(code))
            sim_text = ''.join(v for _t, v, _o in surviving)
            assert sim_text == real_text

            surviving_offsets = set()
            for _t, value, offsets in surviving:
                assert len(value) == len(offsets)
                surviving_offsets.update(offsets)
            for offset in removed:
                assert offset not in surviving_offsets
                assert 0 <= removed[offset] < len(chain)
            for offset, _label, removed_by in entries:
                assert removed_by == removed.get(offset)


# ---------------------------------------------------------------------------
# source line numbering
# ---------------------------------------------------------------------------

class TestLineNumbers:

    def test_crlf_counts_as_one_break(self):
        code = 'a\r\nb\r\nc\nd'
        assert source_line_of(code, 0) == 1
        assert source_line_of(code, 3) == 2   # 'b'
        assert source_line_of(code, 6) == 3   # 'c'
        assert source_line_of(code, 8) == 4   # 'd'

    def test_bare_cr_counts_as_one_break(self):
        code = 'a\rb\rc'
        assert source_line_of(code, 0) == 1
        assert source_line_of(code, 2) == 2
        assert source_line_of(code, 4) == 3


# ---------------------------------------------------------------------------
# HTML rendering
# ---------------------------------------------------------------------------

class TestHtmlRendering:

    def test_surviving_marker_rendered_in_place(self):
        code = 'x = ' + LRM + '1\n'
        html = highlight(code, PythonLexer(),
                         HtmlFormatter(review_controls=True, nowrap=True))
        assert ('<span class="review-control" data-source-offset="4">'
                '[U+200E]</span>') in html
        assert not any(ord(c) in REVIEW_CONTROL_CHARACTERS for c in html)

    def test_removed_marker_rendered_after_code(self):
        code = LRM + 'x = 1\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=1))
        html = highlight(code, lexer,
                         HtmlFormatter(review_controls=True, nowrap=True))
        assert ('<span class="review-control-removed" '
                'data-removed-offset="0" data-removed-by="0">'
                '[U+200E]</span>') in html
        # removed markers never appear as in-place markers
        assert 'data-source-offset="0"' not in html

    def test_removed_spans_follow_source_order(self):
        code = LRM + 'a\n' + RLM + 'b\n' + ALM + 'c\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=1))
        html = highlight(code, lexer,
                         HtmlFormatter(review_controls=True, nowrap=True))
        pos_lrm = html.index('data-removed-offset="0"')
        pos_rlm = html.index('data-removed-offset="3"')
        pos_alm = html.index('data-removed-offset="6"')
        assert pos_lrm < pos_rlm < pos_alm
        assert '[U+200E]' in html and '[U+200F]' in html and '[U+061C]' in html

    def test_code_still_escaped_and_highlighted(self):
        code = 'x = "a < b" ' + LRM + '\n'
        html = highlight(code, PythonLexer(),
                         HtmlFormatter(review_controls=True, nowrap=True))
        assert '&lt;' in html
        assert 'class=' in html  # syntax highlighting spans still present

    def test_inline_linenos_show_original_lines(self):
        code = 'a = 1\r\n' + LRM + 'b = 2\r\n'
        html = highlight(code, PythonLexer(),
                         HtmlFormatter(review_controls=True,
                                       linenos='inline'))
        assert 'class="linenos">1' in html
        assert 'class="linenos">2' in html

    def test_hl_lines_use_original_line_numbers(self):
        # gobble n=5 removes the whole content of line 2 ("y = 2"), leaving
        # an empty rendered line that keeps original line number 2.
        code = LRM + LRM + LRM + LRM + 'x = 1\ny = 2\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=5))
        html = highlight(code, lexer,
                         HtmlFormatter(review_controls=True, hl_lines=[2]))
        assert 'hll' in html
        # the surviving first line must not be highlighted instead
        first_line, rest = html.split('\n', 1)
        assert 'hll' not in first_line

    def test_hl_lines_selecting_removed_line_never_moves(self):
        code = LRM + LRM + LRM + LRM + 'x = 1\ny = 2\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=5))
        html = highlight(code, lexer,
                         HtmlFormatter(review_controls=True, hl_lines=[99]))
        assert 'hll' not in html

    def test_hl_lines_with_stripped_leading_lines(self):
        code = '\n\n' + LRM + 'x = 1\ny = 2\n'
        # original line 1 is stripped by stripnl; selecting it highlights
        # nothing rather than the first *rendered* line
        html = highlight(code, PythonLexer(),
                         HtmlFormatter(review_controls=True,
                                       linenos='inline', hl_lines=[1]))
        assert 'hll' not in html
        assert 'class="linenos">3' in html

        html2 = highlight(code, PythonLexer(),
                          HtmlFormatter(review_controls=True,
                                        linenos='inline', hl_lines=[3]))
        assert 'hll' in html2

    def test_normal_highlight_without_flag_unchanged(self):
        code = 'x = ' + LRM + '1\n'
        normal = highlight(code, PythonLexer(), HtmlFormatter(nowrap=True))
        assert 'review-control' not in normal
        assert 'data-source-offset' not in normal

    def test_review_and_normal_identical_without_controls(self):
        code = 'def f():\n    return 1\n'
        normal = highlight(code, PythonLexer(), HtmlFormatter())
        reviewed = highlight(code, PythonLexer(),
                             HtmlFormatter(review_controls=True))
        assert normal == reviewed

    def test_css_contains_review_classes(self):
        css = HtmlFormatter().get_style_defs()
        assert '.review-control' in css
        assert '.review-control-removed' in css

    def test_nowrap_and_noclasses(self):
        code = LRM + 'x\n'
        lexer = PythonLexer()
        lexer.add_filter(GobbleFilter(n=1))
        html = highlight(code, lexer, HtmlFormatter(
            review_controls=True, nowrap=True, noclasses=True))
        assert 'review-control-removed' in html
        assert 'data-removed-by="0"' in html
        assert '<pre' not in html

    def test_table_linenos_original_numbers(self):
        code = 'a = 1\r\n' + LRM + 'b\n'
        html = highlight(code, PythonLexer(), HtmlFormatter(
            review_controls=True, linenos='table'))
        assert 'linenos' in html
        assert '>1<' in html and '>2<' in html
