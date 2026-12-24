import { Resvg } from "@resvg/resvg-js"
import pngToIco from "png-to-ico"
import { readFile, writeFile } from "node:fs/promises"
import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import Coast from "./src/Coast.tsx"
const src = await readFile("public/folio.svg")
const pngs = [16, 32, 48, 64, 128, 256].map((value) =>
  new Resvg(src, { fitTo: { mode: "width", value } }).render().asPng(),
)
await writeFile("dist/folio.ico", await pngToIco(pngs))
const illustration = renderToStaticMarkup(createElement(Coast, { cover: true }))
const art = new Resvg(illustration, { fitTo: { mode: "width", value: 1000 } }).render()
await writeFile("dist/sample.png", art.asPng())
