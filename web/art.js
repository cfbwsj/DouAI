const paths = {
  arrow:'M4 12h16m-7-7 7 7-7 7', back:'M20 12H4m7 7-7-7 7-7',
  history:'M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l4 2',
  bot:'M12 3v4m-2-4h4M4 10q0-3 3-3h10q3 0 3 3v7q0 3-3 3H7q-3 0-3-3zM1 12v4m22-4v4M9 12v2m6-2v2m-5 3h4',
  people:'M15 21v-2a6 6 0 0 0-12 0v2m6-11a4 4 0 1 0 0-8 4 4 0 1 0 0 8m7-7a4 4 0 0 1 0 7m2 4q4 1 4 7',
  undo:'M3 10h11a6 6 0 0 1 0 12H9M9 4l-6 6 6 6',
  swap:'M3 7h18l-5-5m5 15H3l5 5', close:'M5 5l14 14M19 5 5 19',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2.2q-2 1-2 3M12 18v-.5',
  refresh:'M21 11a9 9 0 1 0-2 7m2-13v6h-6',
  settings:'M3 6h6m4 0h8M3 18h11m4 0h3M3 12h2m4 0h12M9 4v4m5 8v4M6 10v4',
  plus:'M12 4v16M4 12h16', spark:'M10 4Q9 12 2 13q7 1 8 9 1-8 8-9-7-1-8-9M19 2v6m-3-3h6'
}
export const icon = key => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key]}"/></svg>`

export function portrait(lord, variant) {
  return `<svg viewBox="0 0 80 80" aria-hidden="true" class="portrait">
    <circle cx="40" cy="40" r="40" fill="${lord?'#df9243':variant?'#6a99a0':'#8fa47a'}"/>
    <path fill="${lord?'#9e3f2c':variant?'#315272':'#306555'}" d="M8 80q4-24 32-24t32 24"/>
    <path fill="#fcdeac" d="M33 55v9l7 6 7-6v-9"/>
    <rect x="18" y="14" width="44" height="45" rx="18" fill="#242226"/>
    <path fill="#ffc890" d="M23 33q12 0 20-10 4 8 14 9v14q-1 16-17 16T23 46"/>
    <path stroke="#382722" stroke-width="3" stroke-linecap="round" d="M31 40v3m18-3v3m-13 9q4 3 8 0" fill="none"/>
    ${lord?'<path fill="#242226" d="M40 47q4-2 13 6-8 2-13-2-5 4-13 2 9-8 13-6M17 29Q15 8 40 8t23 21"/><path d="M17 25h46" stroke="#963932" stroke-width="8"/><circle cx="40" cy="25" r="6" fill="#ffd076"/>':'<path fill="#ffce7d" d="M8 30 40 8l32 22q-32 7-64 0"/><path d="M18 29q22 3 44 0" stroke="#be7936" stroke-width="3"/>'}
  </svg>`
}

function chip(x,y,color,angle) {
  return `<g transform="translate(${x} ${y}) rotate(${angle}) scale(1 .76)">
    ${[10,5,0].map(d=>`<g transform="translate(0 ${d})"><circle r="55" fill="${color}" stroke="#271c14" stroke-width="2"/><circle r="48" fill="none" stroke="#faedce" stroke-width="12" stroke-dasharray="18 19.7"/></g>`).join('')}
    <circle r="36" fill="none" stroke="#ffe1a0" stroke-width="2"/>
    <circle r="31" fill="none" stroke="#ffe1a0" stroke-dasharray="3 4"/>
    <text y="15" text-anchor="middle" font-size="43" fill="#ffdf96">♠</text>
  </g>`
}

export function hero() {
  const suits = ['♣','♦','♠','♥']
  return `<svg class="heroArt" viewBox="0 0 570 400" aria-hidden="true">
  <defs>
    <linearGradient id="paper" x2=".3" y2="1"><stop stop-color="#fffef9"/><stop offset="1" stop-color="#e6dfcf"/></linearGradient>
    <filter id="shadow" x="-60%" y="-50%" width="230%" height="230%"><feDropShadow dx="-5" dy="10" stdDeviation="10" flood-color="#00160f" flood-opacity=".45"/></filter>
  </defs>
  <g transform="translate(276 480)">
  ${suits.map((s,i)=>`<g transform="rotate(${i*17-26}) translate(-92 -432)" filter="url(#shadow)" fill="${i%2?'#ca3c37':'#172824'}">
    <rect y="4" width="184" height="264" rx="13" fill="#bcb9a9"/>
    <rect width="184" height="264" rx="13" fill="url(#paper)"/>
    <rect x="7" y="7" width="170" height="250" rx="9" fill="none" stroke="#b79857" stroke-opacity=".65"/>
    ${['','rotate(180 92 132)'].map(t=>`<g transform="${t}" text-anchor="middle"><text x="26" y="42" font-size="36" font-weight="bold">A</text><text x="26" y="69" font-size="31">${s}</text></g>`).join('')}
    <text x="92" y="173" font-size="122" text-anchor="middle">${s}</text>
    <text x="92" y="206" text-anchor="middle" font-size="10" letter-spacing="4" fill="#87662d">DOUAI</text>
  </g>`).join('')}
  </g>
  <g filter="url(#shadow)">${chip(124,304,'#953d2e',15)}${chip(125,288,'#c44a39',-8)}${chip(200,323,'#123f38',-18)}</g>
  </svg>`
}
