export function briefKnowledge(text:string):string {
 const sentences=text.match(/[^。！？]+[。！？]?/g)??[text]
 if(sentences.length<=2)return text
 const boundary=[...sentences.slice(1)].reverse().find(line=>/抽象概念|并不对应|不保证|不等于|不能保证/.test(line))
 return [sentences[0],boundary??sentences[1]].join('')
}
