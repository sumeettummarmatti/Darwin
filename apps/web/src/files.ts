// Reads a chosen file into what the server takes: its name, its kind and its contents as text.
export async function readFile(file: File) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = "";
  bytes.forEach((b) => { text += String.fromCharCode(b); });
  return { name: file.name, kind: file.type, data: btoa(text) };
}

// A photo drawn again at a sensible size. Drawing it again also leaves out where and when the phone took it.
export async function smallPhoto(file: File, most = 1400) {
  const picture = await createImageBitmap(file);
  const scale = Math.min(1, most / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(picture.width * scale);
  canvas.height = Math.round(picture.height * scale);
  const pen = canvas.getContext("2d")!;
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  return { name: "photo.jpg", kind: "image/jpeg", data: canvas.toDataURL("image/jpeg", 0.82).split(",")[1] };
}
