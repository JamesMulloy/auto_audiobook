/** Original scalable endpaper for the sample book. */
export default function Coast({ cover = false }: { cover?: boolean }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={cover ? "140 0 332 332" : "0 0 490 332"}
      preserveAspectRatio="xMidYMid slice"
      className="coast"
      aria-hidden
    >
      <defs>
        <linearGradient id="sky" x2="0" y2="1">
          <stop stopColor="#123c43" />
          <stop offset="1" stopColor="#85aa99" />
        </linearGradient>
        <linearGradient id="surf" x2="0" y2="1">
          <stop stopColor="#4a8a89" />
          <stop offset="1" stopColor="#183e44" />
        </linearGradient>
        <pattern id="hatch" width="4" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
          <path d="M0 0v6" stroke="#eebb8b" strokeWidth=".85" opacity=".42" />
        </pattern>
      </defs>
      <path fill="url(#sky)" d="M0 0h490v332H0z" />
      {Array.from({ length: 64 }, (_, i) => (
        <circle
          key={i}
          cx={(119 * i + 5) % 481}
          cy={(83 * i + 31) % 155}
          r={i % 7 === 0 ? 1.45 : 0.72}
          fill="#ffedc2"
          opacity={0.3 + (i % 4) * 0.16}
        />
      ))}
      <circle cx="293" cy="106" r="68" fill="#f5ba82" />
      <circle cx="293" cy="106" r="64" stroke="#fbd5a4" strokeWidth="1.3" fill="none" />
      <g stroke="#ffddab" strokeWidth=".7" fill="none" opacity=".6">
        {Array.from({ length: 8 }, (_, i) => (
          <circle
            key={i}
            cx="293"
            cy="106"
            r={73 + i * 5}
            strokeDasharray="68 9 12 7 18 6 155 115 85"
            opacity={1 - i / 9}
          />
        ))}
      </g>
      <path
        d="M0 115Q57 126 79 116T164 130L225 139H0M393 113l46-5 18-9 33 4v13z"
        fill="#afc6aa"
        opacity=".6"
      />
      <path
        d="M0 177L76 155l19 4 47-17 83 20 48 16 27 15H0M490 148l-43 3-41-10-63 35-34 14h181"
        fill="#426968"
      />
      <path d="M0 185h490v147H0z" fill="url(#surf)" />
      {Array.from({ length: 90 }, (_, i) => (
        <path
          key={i}
          d={
            "M" +
            (((i * 83) % 485) - 38) +
            " " +
            (187 + ((i * 11) % 141)) +
            "q16 -3 " +
            ((i % 8) * 6 + 12) +
            " 0"
          }
          stroke={i % 5 === 0 ? "#f6c296" : "#a5c5b4"}
          strokeWidth={(i % 3) * 0.4 + 0.5}
          fill="none"
          opacity={0.35 + (i % 3) * 0.14}
        />
      ))}
      <path d="M268 188h50l-13 3 27 2-47 2 22 2-56 3 24-7-39-2zM271 204h51l-28 4-39-1z" fill="#f1be8a" />
      <g fill="none" stroke="#16383a" strokeLinecap="round" strokeWidth="2">
        <path d="M211 94q6 0 10 5 1-7 9-11M246 73q8-3 12 2 2-7 10-7M223 74q5 0 7 3 2-5 6-6" />
      </g>
      <path fill="#ffedbd" opacity=".33" d="M344 86 0 39v70l344-17z" />
      <path d="M324 181l12-78h21l11 78z" fill="#f6e1b3" />
      <path d="M347 103h10l11 78h-19z" fill="#bc6543" />
      <path d="M330 144l4-18h27l3 18z" fill="#c85d45" />
      <path d="M334 102V84h25v18zm-4-19 17-13 16 13zm-2 20h36v5h-36z" fill="#19383a" />
      <path d="M338 86h7v13h-7zm10 0h7v13h-7z" fill="#ffdf8c" />
      <path d="M341 117v6m-3 30v6m9-89v-8" stroke="#18383b" strokeWidth="3" />
      <path d="M365 177v-19l15-13 16 13v19z" fill="#f2cd95" />
      <path d="M359 160l20-17 11 3 14 14-15-2-10-9-12 11z" fill="#a95439" />
      <path d="M376 178v-13h7v13" fill="#244343" />
      <path d="M490 178l-46-3-47-6-71 5-33 14-4 15-28 9-4 18-31 10 4 19 84 20 176-11" fill="#183d3d" />
      <path d="M490 180l-61 4-25-6-64 1-39 4 26-13 82-5z" fill="#d38a5c" />
      <path d="M317 182l-28 40-17 20 44-8 35-34 17-14-5 27 70-40-48 9-19-5z" fill="url(#hatch)" />
      <path d="M0 203l52 9 24-11 84 33 56 28 57-4 28-13 36 3 49-31 50 1 54-13v127H0" fill="#102f32" />
      {Array.from({ length: 23 }, (_, i) => {
        let x = i < 12 ? i * 13 : 364 + 11 * (i - 12),
          h = 21 + ((i * 27) % 59),
          y = i < 12 ? 228 + i * 3 : 255 - (i - 12) * 3
        return (
          <path
            key={i}
            transform={"translate(" + x + " " + y + ") scale(" + h / 55 + ")"}
            d="M0-62l-9 25 5-2-10 19 6-3-11 21h38L9-22l6 3L4-41l5 4z"
            fill="#0f3031"
          />
        )
      })}
    </svg>
  )
}
