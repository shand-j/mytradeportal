import { useEffect, useState, type RefObject } from 'react'

export function useTourScroller(root: RefObject<HTMLElement | null>) {
  const [activeStop, setActiveStop] = useState(0)

  useEffect(() => {
    const section = root.current
    if (!section) return

    const stops = Array.from(section.querySelectorAll<HTMLElement>('[data-tour-stop]'))
    let frame = 0
    let inRange = false

    const update = () => {
      frame = 0
      if (!inRange || stops.length === 0) return
      const viewportCentre = window.innerHeight / 2
      let nearest = 0
      let nearestDistance = Number.POSITIVE_INFINITY
      stops.forEach((stop, index) => {
        const rect = stop.getBoundingClientRect()
        const distance = Math.abs(rect.top + rect.height / 2 - viewportCentre)
        if (distance < nearestDistance) {
          nearest = index
          nearestDistance = distance
        }
      })
      setActiveStop(nearest)
    }

    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        inRange = entry.isIntersecting
        schedule()
      },
      { rootMargin: '100px 0px' },
    )

    observer.observe(section)
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    schedule()

    return () => {
      observer.disconnect()
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
      if (frame) cancelAnimationFrame(frame)
    }
  }, [root])

  return activeStop
}
