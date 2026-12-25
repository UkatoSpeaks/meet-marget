/** Margaret's room, flat and quiet. Deliberately no person: the student imagines her, we don't caricature her. */
export function Room({ className = "" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 400 300"
      role="img"
      aria-label="Margaret's room: an armchair by the window, roses on the sill, a cup of tea and a crossword on the table."
      className={className}
    >
      {/* wall and floor */}
      <rect width="400" height="300" fill="#cfdac6" />
      <rect y="236" width="400" height="64" fill="#c4b39b" />
      <rect y="232" width="400" height="6" fill="#f3efe6" />

      {/* window with soft curtains */}
      <rect x="44" y="36" width="140" height="128" rx="4" fill="#f3efe6" />
      <rect x="54" y="46" width="120" height="108" fill="#e6eeee" />
      <circle cx="146" cy="74" r="14" fill="#f6ecd2" />
      <path d="M54 130 q30 -18 60 -4 q30 12 60 -6 v34 h-120z" fill="#c9d6c4" />
      <rect x="111" y="46" width="6" height="108" fill="#f3efe6" />
      <rect x="54" y="97" width="120" height="6" fill="#f3efe6" />
      <path d="M36 30 h26 v140 q-10 6 -26 0z" fill="#e9d9cf" />
      <path d="M166 30 h26 v140 q-16 6 -26 0z" fill="#e9d9cf" />
      <rect x="30" y="26" width="168" height="6" rx="3" fill="#a89a86" />
      <rect x="38" y="164" width="152" height="8" rx="2" fill="#f3efe6" />

      {/* roses in a vase on the sill */}
      <path d="M100 164 h20 l-3 -22 h-14z" fill="#b8c8c2" />
      <path d="M106 142 q-4 -14 -10 -20 M110 142 v-24 M114 142 q4 -12 12 -18" stroke="#5f7a62" strokeWidth="2.5" fill="none" />
      <circle cx="95" cy="120" r="7" fill="#9e3b52" />
      <circle cx="110" cy="114" r="8" fill="#b8566b" />
      <circle cx="127" cy="122" r="7" fill="#9e3b52" />
      <path d="M102 132 q-6 -2 -8 -7 q6 0 8 7z M118 130 q6 -3 9 -8 q-7 1 -9 8z" fill="#5f7a62" />

      {/* small table with tea and the crossword */}
      <rect x="188" y="196" width="64" height="7" rx="3" fill="#a3856a" />
      <rect x="196" y="203" width="5" height="34" fill="#8e7259" />
      <rect x="239" y="203" width="5" height="34" fill="#8e7259" />
      <path d="M194 196 l4 -10 h30 l4 10z" fill="#faf8f3" />
      <path d="M200 192 h24 M204 188 h18" stroke="#7d8c80" strokeWidth="1.2" />
      <g fill="#4b5a50">
        <rect x="204" y="189.5" width="3" height="2" />
        <rect x="214" y="189.5" width="3" height="2" />
        <rect x="208" y="193" width="3" height="2" />
      </g>
      <ellipse cx="240" cy="195" rx="11" ry="2.5" fill="#f3efe6" />
      <path d="M232 182 h16 v8 q0 5 -8 5 q-8 0 -8 -5z" fill="#faf8f3" />
      <path d="M248 184 q6 0 6 4 q0 4 -6 4" stroke="#faf8f3" strokeWidth="2" fill="none" />
      <path d="M237 176 q2 -4 0 -7 M242 176 q2 -4 0 -7" stroke="#faf8f3" strokeWidth="1.5" fill="none" strokeLinecap="round" />

      {/* armchair */}
      <rect x="270" y="124" width="96" height="84" rx="22" fill="#b98b84" />
      <rect x="262" y="176" width="112" height="40" rx="10" fill="#c99a93" />
      <rect x="254" y="160" width="24" height="60" rx="10" fill="#b98b84" />
      <rect x="358" y="160" width="24" height="60" rx="10" fill="#b98b84" />
      <rect x="286" y="148" width="64" height="24" rx="10" fill="#d4aaa2" />
      <rect x="266" y="218" width="6" height="18" rx="2" fill="#8e7259" />
      <rect x="364" y="218" width="6" height="18" rx="2" fill="#8e7259" />
      <path d="M296 146 l40 -6 l6 22 l-40 6z" fill="#efe4d3" />
      <path d="M302 152 h30 M304 158 h30" stroke="#d9c9b2" strokeWidth="2" />
    </svg>
  );
}
