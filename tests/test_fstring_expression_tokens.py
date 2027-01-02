import ast
import sys
import token
import tokenize
import unittest

from asttokens import ASTText, ASTTokens, util


SUPPORTS_FSTRING_EXPRESSION_TOKENS = (
    sys.implementation.name == 'cpython' and sys.version_info >= (3, 12)
)


@unittest.skipUnless(SUPPORTS_FSTRING_EXPRESSION_TOKENS, 'Requires CPython 3.12+ f-string tokens')
class TestFstringExpressionTokens(unittest.TestCase):
    def assert_marked_expression(self, atok, node, text):
        self.assertEqual(atok.get_text(node), text)
        self.assertIs(node.first_token, atok.tokens[node.first_token.index])
        self.assertIs(node.last_token, atok.tokens[node.last_token.index])
        start, end = atok.get_text_range(node)
        self.assertEqual(atok.text[start:end], text)
        self.assertEqual((node.first_token.startpos, node.last_token.endpos), (start, end))
        self.assertEqual(list(atok.get_tokens(node, include_extra=True)),
                         atok.tokens[node.first_token.index:node.last_token.index + 1])

    def test_nested_fstrings_and_format_fields(self):
        source = '(f"prefix {func(kwarg=f\'{value!r}\')} {amount:{width}.{precision}f}" " suffix")'
        atok = ASTTokens(source, parse=True)
        joined = atok.tree.body[0].value
        call_field, amount_field = [n for n in joined.values if isinstance(n, ast.FormattedValue)]
        nested = call_field.value.keywords[0].value
        self.assert_marked_expression(atok, joined, source[1:-1])
        self.assert_marked_expression(atok, call_field.value, "func(kwarg=f'{value!r}')")
        self.assert_marked_expression(atok, nested, "f'{value!r}'")
        self.assert_marked_expression(atok, nested.values[0].value, 'value')
        self.assert_marked_expression(atok, amount_field.value, 'amount')
        width, precision = [n.value for n in amount_field.format_spec.values
                            if isinstance(n, ast.FormattedValue)]
        self.assert_marked_expression(atok, width, 'width')
        self.assert_marked_expression(atok, precision, 'precision')

        # Interpolation delimiters, format specs, and literal text fragments are not expressions
        # whose tokens can necessarily be mapped to a simple source range. Keep them unmarked.
        for wrapper in (call_field, amount_field, nested.values[0], amount_field.format_spec):
            self.assertFalse(hasattr(wrapper, 'first_token'))
            self.assertEqual(atok.get_text(wrapper), '')
        self.assertFalse(hasattr(joined.values[0], 'first_token'))
        self.assertNotIn(width, list(util.walk(atok.tree)))
        self.assertIn(width, list(util.walk(atok.tree, include_joined_str=True)))

    def test_debug_fields_keep_literal_fragments_unmarked(self):
        source = 'f"prefix {{literal}} {value=} {42}"'
        atok = ASTTokens(source, parse=True)
        joined = atok.tree.body[0].value
        fields = [n for n in joined.values if isinstance(n, ast.FormattedValue)]
        self.assert_marked_expression(atok, fields[0].value, 'value')
        self.assert_marked_expression(atok, fields[1].value, '42')
        for literal in (n for n in joined.values if isinstance(n, ast.Constant)):
            self.assertFalse(hasattr(literal, 'first_token'))
            self.assertEqual(atok.get_text(literal), '')

    def test_multiline_utf8_manual_mark_and_comments(self):
        source = 'f"""{\n    (café + # addition\n     1)\n}"""'
        tree = ast.parse(source)
        atok = ASTTokens(source)
        atok.mark_tokens(tree)
        expression = tree.body[0].value.values[0].value
        self.assert_marked_expression(atok, expression, 'café + # addition\n     1')
        self.assert_marked_expression(atok, expression.left, 'café')
        self.assert_marked_expression(atok, expression.right, '1')
        self.assertEqual([t.string for t in atok.get_tokens(expression)], ['café', '+', '1'])
        self.assertIn('# addition', [t.string for t in atok.get_tokens(expression, include_extra=True)])
        self.assertEqual(ASTText(source, tree).get_text(expression), atok.get_text(expression))

    def test_legacy_custom_tokens_do_not_mark_partial_tokens(self):
        source = 'f"{value + 1}"'
        # Callers may provide tokens instead of using the runtime's tokenizer.
        # An indivisible STRING token is not an exact range for its fields.
        supplied = [
            tokenize.TokenInfo(token.STRING, source, (1, 0), (1, len(source)), source),
            tokenize.TokenInfo(token.NEWLINE, '', (1, len(source)), (1, len(source) + 1), ''),
            tokenize.TokenInfo(token.ENDMARKER, '', (2, 0), (2, 0), ''),
        ]
        tree = ast.parse(source)
        joined = tree.body[0].value
        value = joined.values[0].value
        atok = ASTTokens(source, tree=tree, tokens=supplied)
        self.assertEqual(atok.get_text(joined), source)
        self.assertEqual(atok.get_text(value), '')
        self.assertFalse(hasattr(value, 'first_token'))

        # Re-marking the same tree must not leave token indices belonging to a
        # previous, different token stream. Marking it again later should work.
        self.assert_marked_expression(ASTTokens(source, tree=tree), value, 'value + 1')
        atok = ASTTokens(source, tree=tree, tokens=supplied)
        self.assertEqual(atok.get_text(value), '')
        self.assertFalse(hasattr(value, 'first_token'))
        self.assertFalse(hasattr(value, 'last_token'))
        self.assert_marked_expression(ASTTokens(source, tree=tree), value, 'value + 1')

    @unittest.skipUnless(sys.version_info >= (3, 14), 'Requires template strings')
    def test_does_not_mark_template_string_contents(self):
        atok = ASTTokens("f\"{t'hello {name}'}\"", parse=True)
        template = atok.tree.body[0].value.values[0].value
        self.assertEqual(atok.get_text(template), '')
        self.assertEqual(atok.get_text(template.values[-1].value), '')

    def test_expression_forms_match_ast_source_segments(self):
        expressions = ('(lambda x: x + 1)(item)', 'items[1:3]', '{1: 2}[1]',
                       '[x * 2 for x in items if x]', '(first, second)',
                       'obj.method("left" "right", option=flag)')
        for text in expressions:
            with self.subTest(text=text):
                source = 'f"{ ' + text + ' }"'
                atok = ASTTokens(source, parse=True)
                value = atok.tree.body[0].value.values[0].value
                self.assert_marked_expression(atok, value, text)
                for node in ast.walk(value):
                    if isinstance(node, ast.expr):
                        self.assert_marked_expression(atok, node, ast.get_source_segment(source, node))


@unittest.skipIf(SUPPORTS_FSTRING_EXPRESSION_TOKENS, 'Only checks the unchanged older behavior')
class TestOlderFstringTokens(unittest.TestCase):
    def test_fstring_inner_nodes_remain_unmarked(self):
        atok = ASTTokens('f"{value + 1}"', parse=True)
        joined = atok.tree.body[0].value
        self.assertEqual(atok.get_text(joined), 'f"{value + 1}"')
        self.assertEqual(atok.get_text(joined.values[0].value), '')
        self.assertFalse(hasattr(joined.values[0].value, 'first_token'))
