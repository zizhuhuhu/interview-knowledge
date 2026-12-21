/** Hide leading YAML front matter in the reader; the source file stays intact. */
export function documentReadingText(text:string):string {
  const header=/^\uFEFF?---[ \t]*\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/.exec(text)
  if(header && /^[ \t]*[\w-]+\s*:/m.test(header[1]) && !/^#{1,6}\s/m.test(header[1]))return text.slice(header[0].length).trimStart()
  return text
}
