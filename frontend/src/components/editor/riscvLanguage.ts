/** CodeMirror syntax highlighting for the supported RISC-V assembly (presentation only). */
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from '@codemirror/language';
import { EditorView } from '@codemirror/view';
import { tags } from '@lezer/highlight';

import { SUPPORTED_MNEMONICS } from '@/lib/riscv';

const MNEMONICS = new Set(SUPPORTED_MNEMONICS);

interface TokenState {
  operands: boolean;
}

export const riscvLanguage = StreamLanguage.define<TokenState>({
  name: 'riscv',
  startState: () => ({ operands: false }),
  token(stream, state) {
    if (stream.sol()) state.operands = false;
    if (stream.eatSpace()) return null;
    if (stream.match('#') || stream.match('//')) {
      stream.skipToEnd();
      return 'comment';
    }
    if (stream.match(/^[A-Za-z_][A-Za-z0-9_]*(?=\s*:)/)) return 'labelName';
    if (stream.eat(':')) return 'punctuation';
    if (stream.match(/^x(?:[12]?[0-9]|3[01])\b/i)) return 'variableName.special';
    if (stream.match(/^[+-]?(?:0[xX][0-9a-fA-F]+|0[bB][01]+|[0-9]+)\b/)) return 'number';
    if (stream.match(/^[(),]/)) return 'punctuation';
    const word = stream.match(/^[A-Za-z_.][A-Za-z0-9_.]*/);
    if (word && Array.isArray(word)) {
      const text = word[0].toLowerCase();
      if (!state.operands) {
        state.operands = true;
        return MNEMONICS.has(text) ? 'keyword' : 'invalid';
      }
      return 'labelName';
    }
    stream.next();
    return null;
  },
  languageData: { commentTokens: { line: '#' } },
});

const highlight = HighlightStyle.define([
  { tag: tags.keyword, color: 'var(--color-primary)', fontWeight: '600' },
  { tag: tags.special(tags.variableName), color: 'var(--color-accent-violet)' },
  { tag: tags.labelName, color: 'var(--color-warning)' },
  { tag: tags.number, color: 'var(--color-stage-ex)' },
  { tag: tags.comment, color: 'var(--color-subtle)', fontStyle: 'italic' },
  { tag: tags.punctuation, color: 'var(--color-muted)' },
  { tag: tags.invalid, color: 'var(--color-danger)', textDecoration: 'underline wavy' },
]);

export const riscvHighlighting = syntaxHighlighting(highlight);

export const editorTheme = EditorView.theme(
  {
    '&': { backgroundColor: 'transparent', color: 'var(--color-foreground)' },
    '.cm-content': { caretColor: 'var(--color-primary)', padding: '10px 0' },
    '.cm-gutters': {
      backgroundColor: 'transparent',
      color: 'var(--color-subtle)',
      border: 'none',
      borderRight: '1px solid var(--color-border)',
    },
    '.cm-activeLine': {
      backgroundColor: 'color-mix(in srgb, var(--color-primary) 6%, transparent)',
    },
    '.cm-activeLineGutter': {
      backgroundColor: 'color-mix(in srgb, var(--color-primary) 12%, transparent)',
      color: 'var(--color-foreground)',
    },
    '.cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection': {
      backgroundColor: 'color-mix(in srgb, var(--color-primary) 22%, transparent)',
    },
    '.cm-cursor': { borderLeftColor: 'var(--color-primary)' },
    '.cm-lintRange-error': {
      backgroundImage: 'none',
      textDecoration: 'underline wavy var(--color-danger)',
      textUnderlineOffset: '3px',
    },
    '.cm-tooltip': {
      backgroundColor: 'var(--color-surface)',
      border: '1px solid var(--color-border-strong)',
      color: 'var(--color-foreground)',
    },
    '.cm-diagnostic-error': { borderLeftColor: 'var(--color-danger)' },
  },
  { dark: false },
);
