import { cn } from "cn"
import { useId } from "react"

type Props = { picture: string | null; signed?: string; plain?: boolean; name: string; place: string; mark: [number, string]; large?: boolean }

/** A postage stamp with their portrait or signature on it, cancelled with the place and a number. */
export function Stamp({ picture, signed, plain, name, place, mark, large }: Props) {
  const ring = useId()
  return (
    <div className="relative shrink-0 self-end sm:self-start select-none" aria-hidden="true">
      <div className="rotate-[1.5deg] drop-shadow-[0_1px_2px_rgb(24_34_92/0.35)]">
        <div className={cn("stamp relative", large ? "h-[308px] w-[280px] max-sm:h-[266px] max-sm:w-[238px]" : "h-[196px] w-[154px] max-sm:h-[154px] max-sm:w-[126px]")}>
          {picture && signed && <img src={signed} alt="" className="absolute right-5 bottom-5 max-h-1/4 max-w-1/2 drop-shadow-[0_1px_2px_rgb(0_0_0/0.6)] brightness-0 invert" />}
          {picture ? (
            <img src={picture} alt="" className={cn("size-full bg-secondary", plain || picture.includes("signature") ? "object-contain p-2" : "object-cover object-top")} />
          ) : (
            <div className="flex size-full items-center justify-center bg-secondary font-heading text-6xl font-semibold">{name[0]}</div>
          )}
        </div>
      </div>
      <svg viewBox="0 0 180 100" className="absolute -bottom-7 -left-24 w-48 overflow-visible text-foreground max-sm:-left-14 max-sm:w-36" fill="none" stroke="currentColor">
        <g strokeWidth="2" opacity="0.8">
          <circle cx="50" cy="50" r="46" />
          <circle cx="50" cy="50" r="29" />
          {[26, 38, 50, 62, 74].map((y) => (
            <path key={y} d={`M${50 + Math.sqrt(46 * 46 - (y - 50) ** 2)} ${y}q12 -8 24 0t24 0t24 0t24 0`} />
          ))}
        </g>
        <path id={ring} stroke="none" d="M50 50m-34.5 0a34.5 34.5 0 1 1 69 0a34.5 34.5 0 1 1 -69 0" />
        <g fill="currentColor" stroke="none" className="font-sans font-bold">
          <text fontSize="11" letterSpacing="0.5">
            <textPath href={`#${ring}`} startOffset="25%" textAnchor="middle">
              {place}
            </textPath>
          </text>
          <text x="50" y="50" textAnchor="middle" fontSize="22">{mark[0]}</text>
          <text x="50" y="63" textAnchor="middle" fontSize="10">{mark[1]}</text>
        </g>
      </svg>
    </div>
  )
}
