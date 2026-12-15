// Run with Node.js and Inkscape on PATH. No npm dependencies.
import {execFileSync} from "node:child_process";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";

const assets = fileURLToPath(new URL("../assets/", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "dynamic-brightness-"));
const sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256];

function render(name, widths) {
  const actions = widths.map(size =>
    `export-width:${size};export-filename:${name}-${size}.png;export-do`
  ).join(";");
  execFileSync("inkscape", [join(assets, name + ".svg"), "--actions=" + actions],
    {cwd: temp, windowsHide: true});
  return new Map(widths.map(size => {
    const png = readFileSync(join(temp, `${name}-${size}.png`));
    if (png.readUInt32BE(16) !== size || png.readUInt32BE(20) !== size) {
      throw new Error(`Unexpected export size for ${name} at ${size}px`);
    }
    return [size, png];
  }));
}

try {
  const small = render("tray_icon", [16, 20, 24, 32, 256]);
  const large = render("app_icon", [...sizes.filter(n => n > 32), 1024]);
  // ICO directory followed by one complete PNG per scale. Zero encodes 256px.
  const directory = Buffer.alloc(6 + sizes.length * 16);
  directory.writeUInt16LE(1, 2);
  directory.writeUInt16LE(sizes.length, 4);
  let offset = directory.length;
  const frames = sizes.map((size, index) => {
    const png = (size <= 32 ? small : large).get(size);
    const pos = 6 + 16 * index;
    directory[pos] = directory[pos + 1] = size % 256;
    directory.writeUInt16LE(1, pos + 4);
    directory.writeUInt16LE(32, pos + 6);
    directory.writeUInt32LE(png.length, pos + 8);
    directory.writeUInt32LE(offset, pos + 12);
    offset += png.length;
    return png;
  });
  writeFileSync(join(assets, "app_icon.ico"), Buffer.concat([directory, ...frames]));
  writeFileSync(join(assets, "app_icon.png"), large.get(1024));
  writeFileSync(join(assets, "tray_icon.png"), small.get(256));
} finally {
  rmSync(temp, {recursive: true, force: true});
}
