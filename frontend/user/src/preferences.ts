export function usePreferences(){
  return {reducedMotion:window.matchMedia('(prefers-reduced-motion: reduce)').matches}
}
