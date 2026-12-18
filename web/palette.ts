export const palette=[['Sky','#DCE8F1'],['Sage','#DDE9D9'],['Lavender','#E6DFF0'],['Peach','#F5E1D0'],['Rose','#F2DDE3'],['Aqua','#D5EAE9'],['Butter','#F4EBCB'],['Steel','#DDE1EA'],['Lilac','#EBDDF0'],['Mint','#D9EDE5'],['Clay','#EDDCD5'],['Stone','#E5E3DF']]
const tones=['#385675','#3E664C','#67527F','#925C36','#934B62','#356B6B','#82702E','#505E79','#795184','#326D56','#875D4D','#69645E']
export const toneFor=(colour:string)=>tones[palette.findIndex(([,v])=>v===colour.toUpperCase())]
