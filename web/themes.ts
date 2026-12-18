export const themes=["Lagoon", "Studio", "Midnight", "Lavender", "Ember", "Graphite"] as const
export const modes=["light","dark","system"] as const
export const appearance=(mode:string,dark:boolean)=> mode==="system"?(dark?"dark":"light"):mode
