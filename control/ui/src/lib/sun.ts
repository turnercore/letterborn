/** How high above the equator the sun stands, in degrees, and over which longitude. To within a few degrees, as a map of the world needs. */
export function sun(at: Date) {
  const day = (at.getTime() - Date.UTC(at.getUTCFullYear(), 0, 1)) / 86_400_000
  const lat = -23.44 * Math.cos((2 * Math.PI * (day + 10)) / 365.24)
  return { lat: Math.abs(lat) < 0.01 ? 0.01 : lat, lon: 180 - (day % 1) * 360 }
}

/** Where day ends on each longitude, as [longitude, latitude], and which pole is dark. */
export function dusk(at: Date) {
  const { lat, lon } = sun(at)
  const line = [...Array(121)].map((_, i) => {
    const east = i * 3 - 180
    return [east, (Math.atan(-Math.cos(((east - lon) * Math.PI) / 180) / Math.tan((lat * Math.PI) / 180)) * 180) / Math.PI]
  })
  return { line, darkPole: lat > 0 ? -90 : 90 }
}
