export interface Tier {
  name: string
  id: 'sole_trader' | 'pro' | 'team'
  tagline: string
  audience: string
  seats: number
  /** Short differentiator line shown in the bordered box on the card. */
  highlight: string
  features: string[]
  featured: boolean
  /** Static prices used when Paddle isn't configured or preview fails. */
  fallbackPrice: { month: string; year: string }
  /** Monthly/yearly Paddle price IDs - empty string when not configured. */
  priceId: { month: string; year: string }
}

/**
 * Current pricing: flat per business with seat-capped tiers (Sole Trader 1
 * user, Pro up to 5, Team up to 15 - mirrors GET /billing/plans), with the
 * quote generator included on every plan (subject to /fair-use).
 */
export const PricingTiers: Tier[] = [
  {
    name: 'Sole Trader',
    id: 'sole_trader',
    tagline: 'One-person bands getting quotes out faster.',
    audience: 'For self-employed tradespeople',
    seats: 1,
    highlight: 'Everything you need to quote, win the job, and get paid.',
    features: [
      '1 user',
      'Your customer page',
      'Quote generator',
      'Job request summaries',
      'Automatic quote & payment reminders',
      'Online card payments',
      'Recent jobs offline + queued edits',
      'Xero & QuickBooks export',
      'Download your data',
    ],
    featured: false,
    fallbackPrice: { month: '£39', year: '£390' },
    priceId: {
      month: import.meta.env.VITE_PADDLE_PRICE_SOLE_TRADER_MONTH ?? '',
      year: import.meta.env.VITE_PADDLE_PRICE_SOLE_TRADER_YEAR ?? '',
    },
  },
  {
    name: 'Pro',
    id: 'pro',
    tagline: 'Busy sparks who want everything in one place.',
    audience: 'Most popular for working electricians',
    seats: 5,
    highlight: 'Help with photos, drawings and customer messages.',
    features: [
      'Everything in Sole Trader',
      'Up to 5 users',
      'Check photos & drawings',
      'A4:2026 EICR drafts + remedial quotes',
      'Customer chat assistant',
      'Team assignment',
      'Shared team calendar',
    ],
    featured: true,
    fallbackPrice: { month: '£59', year: '£590' },
    priceId: {
      month: import.meta.env.VITE_PADDLE_PRICE_PRO_MONTH ?? '',
      year: import.meta.env.VITE_PADDLE_PRICE_PRO_YEAR ?? '',
    },
  },
  {
    name: 'Team',
    id: 'team',
    tagline: 'Firms with multiple jobs on the go.',
    audience: 'For growing firms with people to coordinate',
    seats: 15,
    highlight: 'Runs the whole firm - up to 15 users included at no extra cost.',
    features: [
      'Everything in Pro',
      'Up to 15 users',
      'Choose what staff can do',
      'Team reports',
      'Priority support',
    ],
    featured: false,
    fallbackPrice: { month: '£119', year: '£1,190' },
    priceId: {
      month: import.meta.env.VITE_PADDLE_PRICE_TEAM_MONTH ?? '',
      year: import.meta.env.VITE_PADDLE_PRICE_TEAM_YEAR ?? '',
    },
  },
]

/** Tiers that have at least one Paddle price configured. */
export const configuredTiers = PricingTiers.filter(
  (t) => t.priceId.month || t.priceId.year,
)

export const hasYearlyPricing = configuredTiers.some((t) => t.priceId.year)
