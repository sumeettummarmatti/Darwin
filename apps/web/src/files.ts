// Reads a chosen file into what the server takes: its name, its kind and its contents as text.
export async function readFile(file: File) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = "";
  bytes.forEach((b) => { text += String.fromCharCode(b); });
  return { name: file.name, kind: file.type, data: btoa(text) };
}
