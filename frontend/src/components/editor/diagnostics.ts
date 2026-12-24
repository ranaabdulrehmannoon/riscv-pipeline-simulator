import type { Diagnostic as CmDiagnostic } from '@codemirror/lint';
import type { EditorState } from '@codemirror/state';

import type { Diagnostic } from '@/api/schemas';

/** Convert backend diagnostics (1-based line/column, exclusive end) to document offsets. */
export function toEditorDiagnostics(state: EditorState, diagnostics: Diagnostic[]): CmDiagnostic[] {
  return diagnostics.flatMap((d) => {
    if (d.line < 1 || d.line > state.doc.lines) return [];
    const line = state.doc.line(d.line);
    const from = Math.min(line.from + Math.max(d.column - 1, 0), line.to);
    const to = Math.max(Math.min(line.from + Math.max(d.end_column - 1, 0), line.to), from);
    return [{ from, to, severity: 'error' as const, message: d.message, source: d.code }];
  });
}
