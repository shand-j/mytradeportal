import { useEffect, type RefObject } from 'react'

export function useTourParallax(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const section = root.current
    if (!section) return

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
    const desktop = window.matchMedia('(min-width: 768px)')
    const elements = Array.from(section.querySelectorAll<HTMLElement>('[data-tour-parallax]'))
    let frame = 0
    let inRange = false

    const reset = () => {
      elements.forEach((element) => {
        element.style.transform = ''
      })
    }

    const update = () => {
      frame = 0
      if (!inRange || reducedMotion.matches) {
        reset()
        return
      }
      const viewportCentre = window.innerHeight / 2
      elements.forEach((element) => {
        const rect = element.getBoundingClientRect()
        const speed = Number(desktop.matches ? element.dataset.speed : element.dataset.mobileSpeed)
        const limit = Number(desktop.matches ? element.dataset.limit : element.dataset.mobileLimit)
        if (!Number.isFinite(speed) || !Number.isFinite(limit) || speed === 0) {
          element.style.transform = ''
          return
        }
        const distance = rect.top + rect.height / 2 - viewportCentre
        const offset = Math.max(-limit, Math.min(limit, -distance * speed))
        element.style.transform = `translate3d(0, ${offset.toFixed(2)}px, 0)`
      })
    }

    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        inRange = entry.isIntersecting
        schedule()
      },
      { rootMargin: '160px 0px' },
    )

    observer.observe(section)
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    reducedMotion.addEventListener('change', schedule)
    desktop.addEventListener('change', schedule)
    schedule()

    return () => {
      observer.disconnect()
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
      reducedMotion.removeEventListener('change', schedule)
      desktop.removeEventListener('change', schedule)
      if (frame) cancelAnimationFrame(frame)
      reset()
    }
  }, [root])
}
