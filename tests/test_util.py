# -*- coding: utf-8 -*-
import ast
import io
import sys
import token
import tokenize
import unittest

import pytest

from .context import asttokens
from .tools import get_node_name


class TestUtil(unittest.TestCase):

  def print_timing(self):
    # pylint: disable=no-self-use
    # Test the implementation of asttokens.util.walk, which uses the same approach as
    # visit_tree(). This doesn't run as a normal unittest, but if you'd like to see timings, e.g.
    # after experimenting with the implementation, run this to see them:
    #
    #     nosetests -i print_timing -s tests.test_util
    #
    import timeit
    import textwrap
    setup = textwrap.dedent(
      '''
      import ast, asttokens
      source = "foo(bar(1 + 2), 'hello' + ', ' + 'world')"
      atok = asttokens.ASTTokens(source, parse=True)
      ''')
    print("ast", sorted(timeit.repeat(
      setup=setup, number=10000,
      stmt='len(list(ast.walk(atok.tree)))')))
    print("util", sorted(timeit.repeat(
      setup=setup, number=10000,
      stmt='len(list(asttokens.util.walk(atok.tree)))')))


  source = "foo(bar(1 + 2), 'hello' + ', ' + 'world')"

  def test_walk_ast(self):
    atok = asttokens.ASTTokens(self.source, parse=True)

    def view(node):
      return "%s:%s" % (get_node_name(node), atok.get_text(node))

    scan = [view(n) for n in asttokens.util.walk(atok.tree)]
    self.assertEqual(scan, [
      "Module:foo(bar(1 + 2), 'hello' + ', ' + 'world')",
      "Expr:foo(bar(1 + 2), 'hello' + ', ' + 'world')",
      "Call:foo(bar(1 + 2), 'hello' + ', ' + 'world')",
      'Name:foo',
      'Call:bar(1 + 2)',
      'Name:bar',
      'BinOp:1 + 2',
      'Constant:1',
      'Constant:2',
      "BinOp:'hello' + ', ' + 'world'",
      "BinOp:'hello' + ', '",
      "Constant:'hello'",
      "Constant:', '",
      "Constant:'world'"
    ])

  def test_walk_astroid(self):
    astroid = pytest.importorskip("astroid")
    atok = asttokens.ASTTokens(self.source, tree=astroid.builder.parse(self.source))

    def view(node):
      return "%s:%s" % (get_node_name(node), atok.get_text(node))

    scan = [view(n) for n in asttokens.util.walk(atok.tree)]
    self.assertEqual(scan, [
      "Module:foo(bar(1 + 2), 'hello' + ', ' + 'world')",
      "Expr:foo(bar(1 + 2), 'hello' + ', ' + 'world')",
      "Call:foo(bar(1 + 2), 'hello' + ', ' + 'world')",
      'Name:foo',
      'Call:bar(1 + 2)',
      'Name:bar',
      'BinOp:1 + 2',
      'Const:1',
      'Const:2',
      "BinOp:'hello' + ', ' + 'world'",
      "BinOp:'hello' + ', '",
      "Const:'hello'",
      "Const:', '",
      "Const:'world'"
    ])


  def test_replace(self):
    self.assertEqual(asttokens.util.replace("this is a test", [(0, 4, "X"), (8, 9, "THE")]),
                     "X is THE test")
    self.assertEqual(asttokens.util.replace("this is a test", []), "this is a test")
    self.assertEqual(asttokens.util.replace("this is a test", [(7,7," NOT")]), "this is NOT a test")

    source = "foo(bar(1 + 2), 'hello' + ', ' + 'world')"
    atok = asttokens.ASTTokens(source, parse=True)
    names = [n for n in asttokens.util.walk(atok.tree) if isinstance(n, ast.Name)]
    strings = [n for n in asttokens.util.walk(atok.tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    repl1 = [atok.get_text_range(n) + ('TEST',) for n in names]
    repl2 = [atok.get_text_range(n) + ('val',) for n in strings]
    self.assertEqual(asttokens.util.replace(source, repl1 + repl2),
                     "TEST(TEST(1 + 2), val + val + val)")
    self.assertEqual(asttokens.util.replace(source, repl2 + repl1),
                     "TEST(TEST(1 + 2), val + val + val)")


def test_expect_token():
  atok = asttokens.ASTTokens("a", parse=True)
  tok = atok.tokens[0]
  with pytest.raises(ValueError):
    asttokens.util.expect_token(tok, token.OP)


def test_token_exact_type_matches_tokenize():
  source = "result = (left + right) ** 2 # total\n"
  standard = list(tokenize.generate_tokens(io.StringIO(source).readline))
  annotated = asttokens.ASTTokens(source).tokens
  assert len(annotated) == len(standard)
  for actual, expected in zip(annotated, standard):
    assert actual.exact_type == expected.exact_type
    assert actual[:5] == expected
    assert len(actual) == 8


@pytest.mark.parametrize("operator", token.EXACT_TOKEN_TYPES)
def test_token_exact_type_for_operators(operator):
  fields = (token.OP, operator, (1, 0), (1, len(operator)), operator)
  actual = asttokens.util.Token(*fields, 0, 0, len(operator))
  assert actual.exact_type == tokenize.TokenInfo(*fields).exact_type


@pytest.mark.parametrize("kind, text", [(token.OP, "unknown"), (token.STRING, "+")])
def test_token_exact_type_falls_back_to_type(kind, text):
  actual = asttokens.util.Token(kind, text, (1, 0), (1, len(text)), text, 0, 0, len(text))
  assert actual.exact_type == kind


def test_generate_tokens_normalizes_lone_carriage_returns():
  tokens = list(asttokens.util.generate_tokens("\ry.y\n"))
  coding_tokens = [tok for tok in tokens if tok.type in (token.NAME, token.OP)]

  assert [(tok.type, tok.string, tok.start, tok.end) for tok in coding_tokens] == [
    (token.NAME, "y", (2, 0), (2, 1)),
    (token.OP, ".", (2, 1), (2, 2)),
    (token.NAME, "y", (2, 2), (2, 3)),
  ]

  crlf_tokens = list(asttokens.util.generate_tokens("\r\ny.y\n"))
  assert crlf_tokens[0].string == "\r\n"

  triple_tokens = list(asttokens.util.generate_tokens('value = """a\rb"""\n'))
  string_token = next(tok for tok in triple_tokens if tok.type == token.STRING)
  assert string_token.string == '"""a\nb"""'
  assert string_token.start == (1, 8)
  assert string_token.end == (2, 4)


def test_combine_tokens_whitespace():
    from tokenize import ERRORTOKEN, NAME, OP, generate_tokens
    from asttokens.util import patched_generate_tokens

    # On Python < 3.12, tokenize emits whitespace before a character such as
    # U+2118 (a valid identifier character not matched by \w) as an ERRORTOKEN.
    # It must not be merged into the preceding token, or a keyword and the
    # following identifier become a single NAME token.
    source = "if \u2118:\n  pass\n"
    original_tokens = list(generate_tokens(io.StringIO(source).readline))
    if sys.version_info < (3, 12):
      assert any(tok.type == ERRORTOKEN and tok.string.isspace() for tok in original_tokens)
    patched_tokens = list(patched_generate_tokens(iter(original_tokens)))
    assert [(tok.type, tok.string, tok.start, tok.end) for tok in patched_tokens[:3]] == [
      (NAME, 'if', (1, 0), (1, 2)),
      (NAME, '\u2118', (1, 3), (1, 4)),
      (OP, ':', (1, 4), (1, 5)),
    ]

    source = "x = \u2118\n"
    patched_tokens = list(patched_generate_tokens(iter(generate_tokens(io.StringIO(source).readline))))
    assert [(tok.type, tok.string) for tok in patched_tokens[:3]] == [
      (NAME, 'x'), (OP, '='), (NAME, '\u2118'),
    ]


def test_combine_tokens():
    from tokenize import TokenInfo, generate_tokens, ERRORTOKEN, OP, NUMBER, NAME
    from asttokens.util import combine_tokens, patched_generate_tokens

    text = "℘·2=1"
    original_tokens = []
    for tok in generate_tokens(io.StringIO(text).readline):
      original_tokens.append(tok)
      if tok.type == OP:
        break

    correct_tokens = [
      TokenInfo(NAME, string='℘·2', start=(1, 0), end=(1, 3), line='℘·2=1'),
      TokenInfo(OP, string='=', start=(1, 3), end=(1, 4), line='℘·2=1'),
    ]
    if sys.version_info >= (3, 12):
      # The tokenizing bug was fixed in 3.12, so the original tokens are correct,
      # rather than starting with false ERRORTOKENs.
      assert original_tokens == correct_tokens
    else:
      assert original_tokens == [
        TokenInfo(ERRORTOKEN, string='℘', start=(1, 0), end=(1, 1), line='℘·2=1'),
        TokenInfo(ERRORTOKEN, string='·', start=(1, 1), end=(1, 2), line='℘·2=1'),
        TokenInfo(NUMBER, string='2', start=(1, 2), end=(1, 3), line='℘·2=1'),
        TokenInfo(OP, string='=', start=(1, 3), end=(1, 4), line='℘·2=1'),
      ]
      assert combine_tokens(original_tokens[:1]) == [
        TokenInfo(NAME, string='℘', start=(1, 0), end=(1, 1), line='℘·2=1'),
      ]
      assert combine_tokens(original_tokens[:2]) == [
        TokenInfo(NAME, string='℘·', start=(1, 0), end=(1, 2), line='℘·2=1'),
      ]
      assert combine_tokens(original_tokens[:3]) == [
        TokenInfo(NAME, string='℘·2', start=(1, 0), end=(1, 3), line='℘·2=1'),
      ]

    assert list(patched_generate_tokens(iter(original_tokens))) == correct_tokens
    assert list(patched_generate_tokens(iter(original_tokens[:-1]))) == [
      TokenInfo(NAME, string='℘·2', start=(1, 0), end=(1, 3), line='℘·2=1'),
    ]


if __name__ == "__main__":
  unittest.main()
