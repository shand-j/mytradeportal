export interface Tier {
  name: string
  id: 'sole_trader' | 'pro' | 'team'
  tagline: string
  audience: string
  /** Short differentiator line shown in the bordered box on the card. */
  highlight: string
  features: string[]
  featured: boolean
  /** Future launch prices used only as indicative, non-purchasable pricing. */
  fallbackPrice: { month: string; year: string }
  /** Reserved for a future Paddle catalog; currently not presented as purchasable beta pricing. */
  priceId: { month: string; year: string }
}

/**
 * Future launch planning: flat per business with seat-capped tiers (Sole Trader
 * 1 user, Pro up to 5, Team up to 15). This surface is free during beta and
 * these prices do not create a checkout or trial.
 */
export const PricingTiers: Tier[] = [
  {
    name: 'Sole Trader',
    id: 'sole_trader',
    tagline: 'One-person bands getting quotes out faster.',
    audience: 'For self-employed tradespeople',
    highlight: 'Everything you need to quote, win the job, and get paid.',
    features: [
      '1 user',
      'Customer portal',
      'AI quote drafting',
      'AI intake briefs',
      'Quote & payment chase sequences',
      'Online card payments',
      'Data export',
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
    tagline: 'Busy sparks who want the whole pipeline.',
    audience: 'Most popular for working electricians',
    highlight: 'Adds the AI that does the looking — photos, drawings, and customer chat.',
    features: [
      'Everything in Sole Trader',
      'Up to 5 users',
      'Photo & drawing analysis',
      'Customer-facing AI chat assistant',
      'Priority AI models',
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
    highlight: 'Runs the whole firm — up to 15 users included at no extra cost.',
    features: [
      'Everything in Pro',
      'Up to 15 users',
      'Multi-user scheduling',
      'Roles & permissions',
      'Shared customer portal',
      'Team reporting',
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
