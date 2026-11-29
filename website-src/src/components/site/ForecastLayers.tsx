import { Layers3 } from "lucide-react"
import { Switch } from "@/components/ui/switch"

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 })
const exact = new Intl.NumberFormat("en-US")

type ForecastLayersProps = {
  enabled: boolean
  onEnabledChange: (enabled: boolean) => void
  farOnly: boolean
  onFarOnlyChange: (enabled: boolean) => void
  loading: boolean
  failed: boolean
  onRetry: () => void
  people: { usg: number; farUsg: number } | null
  places: { schools: number; hospitals: number } | null
}

function LayerMetric({ label, value, className = "" }: { label: string; value: string; className?: string }) {
  return (
    <div className={`min-w-0 rounded-xl border bg-background/60 px-3 py-2.5 ${className}`}>
      <dt className="text-xs leading-relaxed text-muted-foreground">{label}</dt>
      <dd className="mt-1 font-mono text-xl leading-tight text-primary tabular-nums">{value}</dd>
    </div>
  )
}

export function ForecastLayers({ enabled, onEnabledChange, farOnly, onFarOnlyChange, loading, failed, onRetry, people, places }: ForecastLayersProps) {
  return (
    <section aria-labelledby="forecast-layers-heading" className="min-w-0 rounded-2xl border bg-card p-4 sm:p-5">
      <div className="flex min-h-11 items-center gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <Layers3 aria-hidden="true" className="size-4" />
        </span>
        <h2 id="forecast-layers-heading" className="flex-1 text-sm font-semibold tracking-normal">Population overlay</h2>
        <Switch
          aria-labelledby="forecast-layers-heading"
          checked={enabled}
          onCheckedChange={onEnabledChange}
          className="relative after:absolute after:-inset-3"
        />
      </div>
      {!enabled ? (
        <p className="mt-2 text-xs leading-relaxed text-muted-foreground">Show population, schools and hospitals in areas with elevated smoke estimates.</p>
      ) : (
        <div className="mt-3 space-y-3 border-t pt-3">
          <label className="flex min-h-11 cursor-pointer items-center justify-between gap-3 text-sm">
            Only 25+ km from a monitor
            <Switch checked={farOnly} onCheckedChange={onFarOnlyChange} />
          </label>
          {failed ? (
            <p className="text-xs leading-relaxed text-muted-foreground" role="status">
              Population data could not load.{" "}
              <button type="button" className="min-h-11 text-primary underline underline-offset-4" onClick={onRetry}>Retry</button>
            </p>
          ) : loading ? (
            <p className="text-xs text-muted-foreground" role="status">Loading population data…</p>
          ) : null}
          {(people || places) && (
            <dl className="grid grid-cols-2 gap-2">
              {people && (
                <LayerMetric
                  className="col-span-2"
                  label={farOnly ? "Residents 25+ km from a monitor" : "Residents"}
                  value={compact.format(farOnly ? people.farUsg : people.usg)}
                />
              )}
              {places && (
                <>
                  <LayerMetric label="Public school locations" value={exact.format(places.schools)} />
                  <LayerMetric label="Hospital locations" value={exact.format(places.hospitals)} />
                </>
              )}
            </dl>
          )}
          <p className="text-xs leading-relaxed text-muted-foreground">
            Counts use this hour’s estimated outdoor PM₂.₅ at or above 35.5 µg/m³. School and hospital counts use rounded locations across the full map.
          </p>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Dots show population by size and neighborhood income by color. A red ring marks locations 25 km or farther from a monitor.
          </p>
        </div>
      )}
    </section>
  )
}
