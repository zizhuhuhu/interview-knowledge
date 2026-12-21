export interface SourceHighlight { documentId:string; documentName:string; heading:string; locator:string }
export interface HighlightedKnowledge { sourceHighlights?:SourceHighlight[] }

export function sourceHighlights(node:HighlightedKnowledge, documentId?:string):SourceHighlight[] {
  return (node.sourceHighlights??[]).filter(mark=>!documentId||documentId==='all'||mark.documentId===documentId)
}
export function isSourceHighlighted(node:HighlightedKnowledge, documentId?:string):boolean {
  return sourceHighlights(node, documentId).length>0
}
