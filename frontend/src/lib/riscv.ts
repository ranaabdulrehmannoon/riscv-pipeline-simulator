/**
 * Presentation helpers for RISC-V assembly. Nothing here simulates or
 * interprets instructions; all semantics come from the backend.
 */

export const SUPPORTED_MNEMONICS: readonly string[] = [
  'add', 'sub', 'and', 'or', 'xor', 'slt', 'addi', 'lw', 'sw', 'beq', 'bne', 'blt', 'bge',
]; // prettier-ignore

const COMMENT = /(#|\/\/)/;
const LABEL = /^\s*([^\s:,()]+)\s*:/;

/**
 * Normalise whitespace only: labels at column 0, instructions indented,
 * `mnemonic op1, op2, op3`, memory operands as `imm(reg)`, comments aligned.
 * Tokens themselves are never changed, so the program's meaning is unchanged;
 * the backend still validates the result.
 */
export function formatAssembly(source: string, commentColumn = 28): string {
  const lines = source.replace(/\r\n?/g, '\n').split('\n');
  const formatted = lines.map((raw) => {
    const commentIndex = raw.search(COMMENT);
    let code = commentIndex === -1 ? raw : raw.slice(0, commentIndex);
    const comment = commentIndex === -1 ? '' : raw.slice(commentIndex).trim();

    const labels: string[] = [];
    let match = LABEL.exec(code);
    while (match) {
      labels.push(`${match[1] ?? ''}:`);
      code = code.slice(match[0].length);
      match = LABEL.exec(code);
    }

    const instruction = formatInstruction(code.trim());
    let body = labels.length > 0 ? labels.join(' ') : '';
    if (instruction) {
      body = labels.length > 0 ? `${body} ${instruction}` : `    ${instruction}`;
    }
    if (!comment) return body;
    if (!body) return comment;
    return body.length >= commentColumn
      ? `${body} ${comment}`
      : `${body.padEnd(commentColumn)}${comment}`;
  });
  return formatted
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trimEnd()
    .concat('\n');
}

function formatInstruction(code: string): string {
  if (!code) return '';
  const firstSpace = code.search(/\s/);
  if (firstSpace === -1) return code;
  const mnemonic = code.slice(0, firstSpace);
  const operands = code
    .slice(firstSpace)
    .split(',')
    .map((operand) =>
      operand
        .trim()
        .replace(/\s*\(\s*/g, '(')
        .replace(/\s*\)/g, ')'),
    )
    .join(', ');
  return `${mnemonic} ${operands}`;
}
