/** CodeMirror 6 editor for RISC-V assembly with backend diagnostics shown inline. */
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands';
import { lintGutter, setDiagnostics } from '@codemirror/lint';
import { EditorState } from '@codemirror/state';
import {
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
} from '@codemirror/view';
import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react';

import type { Diagnostic } from '@/api/schemas';

import { toEditorDiagnostics } from './diagnostics';

import { editorTheme, riscvHighlighting, riscvLanguage } from './riscvLanguage';

export interface AssemblyEditorHandle {
  focusLine: (line: number, column?: number) => void;
}

export const AssemblyEditor = forwardRef<
  AssemblyEditorHandle,
  {
    value: string;
    onChange: (value: string) => void;
    diagnostics: Diagnostic[];
    ariaLabel?: string;
  }
>(function AssemblyEditor({ value, onChange, diagnostics, ariaLabel = 'Assembly source' }, ref) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);

  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  useEffect(() => {
    if (host.current === null) return undefined;
    const editor = new EditorView({
      parent: host.current,
      state: EditorState.create({
        doc: value,
        extensions: [
          lineNumbers(),
          highlightActiveLineGutter(),
          highlightActiveLine(),
          history(),
          lintGutter(),
          riscvLanguage,
          riscvHighlighting,
          editorTheme,
          keymap.of([indentWithTab, ...defaultKeymap, ...historyKeymap]),
          EditorView.contentAttributes.of({ 'aria-label': ariaLabel }),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) onChangeRef.current(update.state.doc.toString());
          }),
        ],
      }),
    });
    view.current = editor;
    return () => {
      editor.destroy();
      view.current = null;
    };
    // The editor is created once; later value changes are applied below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // External changes (example loaded, formatting) replace the document.
  useEffect(() => {
    const editor = view.current;
    if (editor === null) return;
    const current = editor.state.doc.toString();
    if (current !== value) {
      editor.dispatch({ changes: { from: 0, to: current.length, insert: value } });
    }
  }, [value]);

  useEffect(() => {
    const editor = view.current;
    if (editor === null) return;
    editor.dispatch(setDiagnostics(editor.state, toEditorDiagnostics(editor.state, diagnostics)));
  }, [diagnostics, value]);

  useImperativeHandle(ref, () => ({
    focusLine: (line, column = 1) => {
      const editor = view.current;
      if (editor === null || line < 1 || line > editor.state.doc.lines) return;
      const target = editor.state.doc.line(line);
      const anchor = Math.min(target.from + column - 1, target.to);
      editor.dispatch({ selection: { anchor }, scrollIntoView: true });
      editor.focus();
    },
  }));

  return <div ref={host} className="h-full min-h-0" data-testid="assembly-editor" />;
});
