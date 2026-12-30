export type PlatformId = 'tradify' | 'powered_now' | 'fergus' | 'servicem8' | 'jobber' | 'none'
export type PlanKey = 'sole_trader' | 'pro' | 'team'
export type FeatureSupport = 'yes' | 'no' | 'partial' | 'unknown'
export type BnplProvider = 'klarna' | 'clearpay'

export interface CardFee {
  percentage: number
  fixedPence: number
  label: string
  sourceUrl: string
}

export interface MtpCardTier {
  percentage: number
  fixedPence: number
  /** Monthly card-volume ceiling for this tier (Infinity for the top tier). */
  upTo: number
  label: string
}

export interface MtpCardTierMatch {
  tier: MtpCardTier
  /** Volume at which the next cheaper tier starts, null when already top tier. */
  nextTierAt: number | null
}

export interface BnplFee {
  provider: BnplProvider
  percentage: number
  fixedPence: number
  minInvoiceGbp: number
  label: string
}

export interface BnplProviderResult {
  provider: BnplProvider
  sharePct: number
  monthlyVolume: number
  monthlyFees: number
  label: string
}

export interface CompetitorPlan {
  id: string
  name: string
  monthlyGbp: number
  annualGbp?: number
  maxUsers?: number
  jobsIncluded?: number
}

export interface CompetitorPlatform {
  id: PlatformId
  name: string
  plans: CompetitorPlan[]
  defaultPlanId: string
  sourceUrl: string
  checkedAt: string
  cardFee?: CardFee
  cardNote?: string
  usdToGbp?: number
  fxSourceUrl?: string
  additionalUserMonthly?: number
  perUserPricing?: boolean
}

export interface CalculatorInput {
  platformId: PlatformId
  planId?: string
  users: number
  monthlyCardVolume: number
  averageInvoiceValue: number
  monthlyJobs: number
  /** Share of monthly volume taken as Klarna BNPL, 0-100. Only invoices of
   * £1,000+ can be paid by BNPL, so this is ignored below that invoice value. */
  bnplSharePct: number
  /** Share of monthly volume taken as Clearpay BNPL, 0-100. Same £1,000+ floor. */
  clearpaySharePct: number
}

export interface CostBreakdown {
  monthlySubscription: number
  monthlyCardFees: number
  monthlyTotal: number
  annualSubscription: number
  annualCardFees: number
  annualTotal: number
}

export interface CalculatorResult {
  platform: CompetitorPlatform
  competitorPlan: CompetitorPlan
  recommendedPlan: (typeof MTP_PLANS)[number]
  competitor: CostBreakdown
  ours: CostBreakdown
  monthlySaving: number
  annualSaving: number
  savingPct: number | null
  fixedFeesExcluded: boolean
  cardFeeNote: string
  ourCardTier: MtpCardTierMatch
  bnpl: {
    sharePct: number
    eligible: boolean
    monthlyVolume: number
    monthlyFees: number
    providers: BnplProviderResult[]
  }
}

// My Trade Portal card processing rates per the #478 single payment-margin
// model (owner-approved 28 Dec 2026): volume tiers by monthly card volume per
// business, all +20p per transaction; premium/Amex delta passed through at cost.
const MTP_CARD_TIERS: MtpCardTier[] = [
  { percentage: 2.2, fixedPence: 20, upTo: 5_000, label: '2.2% + 20p' },
  { percentage: 2.0, fixedPence: 20, upTo: 15_000, label: '2.0% + 20p' },
  { percentage: 1.8, fixedPence: 20, upTo: 40_000, label: '1.8% + 20p' },
  { percentage: 1.7, fixedPence: 20, upTo: Number.POSITIVE_INFINITY, label: '1.7% + 20p' },
]

const MTP_CARD_FEE_LABEL = 'My Trade Portal standard UK card rate by monthly volume tier (under £5k: 2.2% + 20p; £5k-£15k: 2.0% + 20p; £15k-£40k: 1.8% + 20p; £40k+: 1.7% + 20p)'

const MTP_BNPL: Record<BnplProvider, BnplFee> = {
  klarna: {
    provider: 'klarna',
    percentage: 5.49,
    fixedPence: 35,
    minInvoiceGbp: 1_000,
    label: 'Klarna BNPL (merchant opt-in) at 5.49% + 35p; only available on invoices of £1,000 or more',
  },
  clearpay: {
    provider: 'clearpay',
    percentage: 6.50,
    fixedPence: 30,
    minInvoiceGbp: 1_000,
    label: 'Clearpay BNPL (merchant opt-in) at 6.50% + 30p; only available on invoices of £1,000 or more',
  },
}

export function mtpCardTierFor(monthlyCardVolume: number): MtpCardTierMatch {
  const volume = Math.max(0, monthlyCardVolume)
  const index = MTP_CARD_TIERS.findIndex((tier) => volume < tier.upTo)
  const safeIndex = index === -1 ? MTP_CARD_TIERS.length - 1 : index
  const tier = MTP_CARD_TIERS[safeIndex]
  const hasNext = safeIndex < MTP_CARD_TIERS.length - 1
  return {
    tier,
    nextTierAt: hasNext && Number.isFinite(tier.upTo) ? tier.upTo : null,
  }
}

const TRADIFY_UK: CardFee = {
  percentage: 1.7,
  fixedPence: 20,
  label: 'Tradify standard UK card rate, including VAT',
  sourceUrl: 'https://www.tradifyhq.com/uk/pricing',
}

const FERGUS_UK: CardFee = {
  percentage: 1.6,
  fixedPence: 20,
  label: 'Fergus published credit-card payment rate',
  sourceUrl: 'https://fergus.com/uk/pricing/',
}

const SERVICEM8_PAY: CardFee = {
  percentage: 1.7,
  fixedPence: 20,
  label: 'ServiceM8 Pay published starting rate',
  sourceUrl: 'https://www.servicem8.com/uk/servicem8-pay',
}

export const MTP_PLANS = [
  { key: 'sole_trader' as const, name: 'Sole Trader', seats: 1, monthlyGbp: 39, annualGbp: 390 },
  { key: 'pro' as const, name: 'Pro', seats: 5, monthlyGbp: 59, annualGbp: 590 },
  { key: 'team' as const, name: 'Team', seats: 15, monthlyGbp: 119, annualGbp: 1190 },
]

export const CHECKED_AT = '2026-12-30'
export const JOBBER_USD_TO_GBP = 0.775

export const PLATFORMS: CompetitorPlatform[] = [
  {
    id: 'tradify',
    name: 'Tradify',
    perUserPricing: true,
    defaultPlanId: 'pro',
    sourceUrl: 'https://www.tradifyhq.com/uk/pricing',
    checkedAt: CHECKED_AT,
    cardFee: TRADIFY_UK,
    plans: [
      { id: 'lite', name: 'Lite', monthlyGbp: 34 },
      { id: 'pro', name: 'Pro', monthlyGbp: 37 },
      { id: 'plus', name: 'Plus', monthlyGbp: 44 },
    ],
  },
  {
    id: 'powered_now',
    name: 'Powered Now',
    perUserPricing: true,
    defaultPlanId: 'professional',
    sourceUrl: 'https://powerednow.com/pricing/',
    checkedAt: CHECKED_AT,
    cardNote: 'Card fees are excluded because no comparable published Powered Now rate was verified.',
    plans: [
      { id: 'business', name: 'Business', monthlyGbp: 28, annualGbp: 280, maxUsers: 1 },
      { id: 'professional', name: 'Professional', monthlyGbp: 32, annualGbp: 320 },
      { id: 'premium', name: 'Premium', monthlyGbp: 40, annualGbp: 400 },
    ],
  },
  {
    id: 'fergus',
    name: 'Fergus',
    perUserPricing: true,
    defaultPlanId: 'pro',
    sourceUrl: 'https://fergus.com/uk/pricing/',
    checkedAt: CHECKED_AT,
    cardFee: FERGUS_UK,
    plans: [
      { id: 'essentials', name: 'Essentials', monthlyGbp: 39 },
      { id: 'pro', name: 'Pro', monthlyGbp: 45 },
    ],
  },
  {
    id: 'servicem8',
    name: 'ServiceM8',
    defaultPlanId: 'growing',
    sourceUrl: 'https://www.servicem8.com/uk/pricing',
    checkedAt: CHECKED_AT,
    cardFee: SERVICEM8_PAY,
    plans: [
      { id: 'free', name: 'Free', monthlyGbp: 0, annualGbp: 0, maxUsers: 1, jobsIncluded: 30 },
      { id: 'starter', name: 'Starter', monthlyGbp: 25, jobsIncluded: 50 },
      { id: 'growing', name: 'Growing', monthlyGbp: 59, jobsIncluded: 150 },
      { id: 'premium', name: 'Premium', monthlyGbp: 119, jobsIncluded: 500 },
      { id: 'premium_plus', name: 'Premium Plus', monthlyGbp: 269, jobsIncluded: 1500 },
    ],
  },
  {
    id: 'jobber',
    name: 'Jobber',
    defaultPlanId: 'grow',
    sourceUrl: 'https://www.getjobber.com/pricing/',
    checkedAt: CHECKED_AT,
    usdToGbp: JOBBER_USD_TO_GBP,
    fxSourceUrl: 'https://www.x-rates.com/average/?from=USD&to=GBP&amount=1&year=2026',
    additionalUserMonthly: 29,
    cardNote: 'Jobber card fees are excluded because no comparable published UK rate was verified. USD subscriptions use a December 2026 average conversion estimate.',
    plans: [
      { id: 'core', name: 'Core', monthlyGbp: 49, annualGbp: 348 },
      { id: 'connect', name: 'Connect', monthlyGbp: 139, annualGbp: 1188 },
      { id: 'grow', name: 'Grow', monthlyGbp: 199, annualGbp: 1788 },
    ],
  },
  {
    id: 'none',
    name: 'None / paper',
    defaultPlanId: 'paper',
    sourceUrl: '',
    checkedAt: CHECKED_AT,
    cardFee: { percentage: 0, fixedPence: 0, label: 'No existing software or card-processing cost', sourceUrl: '' },
    plans: [{ id: 'paper', name: 'Paper / spreadsheets', monthlyGbp: 0, annualGbp: 0 }],
  },
]

export const DEFAULT_INPUT: CalculatorInput = {
  platformId: 'tradify',
  users: 1,
  monthlyCardVolume: 5000,
  averageInvoiceValue: 250,
  monthlyJobs: 100,
  bnplSharePct: 0,
  clearpaySharePct: 0,
}

function finiteNumber(value: unknown, fallback: number): number {
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value))
}

export function normaliseCalculatorInput(input: Partial<CalculatorInput>): CalculatorInput {
  const platformId = PLATFORMS.some((platform) => platform.id === input.platformId)
    ? input.platformId as PlatformId
    : DEFAULT_INPUT.platformId
  return {
    platformId,
    planId: input.planId,
    users: Math.round(clamp(finiteNumber(input.users, 1), 1, 15)),
    monthlyCardVolume: clamp(finiteNumber(input.monthlyCardVolume, 0), 0, 10_000_000),
    averageInvoiceValue: clamp(finiteNumber(input.averageInvoiceValue, 0), 0, 100_000),
    monthlyJobs: Math.round(clamp(finiteNumber(input.monthlyJobs, 1), 1, 10_000)),
    bnplSharePct: clamp(finiteNumber(input.bnplSharePct, 0), 0, 100),
    clearpaySharePct: clamp(finiteNumber(input.clearpaySharePct, 0), 0, 100),
  }
}

export function platformById(platformId: PlatformId): CompetitorPlatform {
  return PLATFORMS.find((platform) => platform.id === platformId) ?? PLATFORMS[0]
}

export function mtpPlanForUsers(users: number) {
  return MTP_PLANS.find((plan) => users <= plan.seats) ?? MTP_PLANS[MTP_PLANS.length - 1]
}

function compatiblePlans(platform: CompetitorPlatform, input: CalculatorInput): CompetitorPlan[] {
  return platform.plans.filter((plan) => {
    if (plan.maxUsers !== undefined && input.users > plan.maxUsers) return false
    if (plan.jobsIncluded !== undefined && input.monthlyJobs > plan.jobsIncluded) return false
    return true
  })
}

export function selectCompetitorPlan(
  platform: CompetitorPlatform,
  input: CalculatorInput,
): CompetitorPlan {
  const compatible = compatiblePlans(platform, input)
  const candidates = compatible.length > 0 ? compatible : [platform.plans[platform.plans.length - 1]]
  return candidates.find((plan) => plan.id === input.planId)
    ?? candidates.find((plan) => plan.id === platform.defaultPlanId)
    ?? candidates[0]
}

function cardFeeFor(
  fee: CardFee | undefined,
  monthlyCardVolume: number,
  averageInvoiceValue: number,
): { fee: number; fixedExcluded: boolean } {
  if (!fee) return { fee: 0, fixedExcluded: false }
  const hasTransactionCount = averageInvoiceValue > 0 && monthlyCardVolume > 0
  const transactions = hasTransactionCount ? monthlyCardVolume / averageInvoiceValue : 0
  return {
    fee: monthlyCardVolume * fee.percentage / 100 + transactions * fee.fixedPence / 100,
    fixedExcluded: fee.fixedPence > 0 && !hasTransactionCount,
  }
}

function money(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100
}

function converted(value: number, platform: CompetitorPlatform): number {
  return value * (platform.usdToGbp ?? 1)
}

function additionalUsersMonthly(platform: CompetitorPlatform, users: number): number {
  return (platform.additionalUserMonthly ?? 0) * Math.max(0, users - 1)
}

function bnplProviderResult(
  provider: BnplProvider,
  sharePct: number,
  monthlyCardVolume: number,
  averageInvoiceValue: number,
): BnplProviderResult {
  const fee = MTP_BNPL[provider]
  const eligible = sharePct > 0 && averageInvoiceValue >= fee.minInvoiceGbp
  const monthlyVolume = eligible ? monthlyCardVolume * sharePct / 100 : 0
  const transactions = eligible && averageInvoiceValue > 0 ? monthlyVolume / averageInvoiceValue : 0
  const monthlyFees = money(
    monthlyVolume * fee.percentage / 100 + transactions * fee.fixedPence / 100,
  )
  return {
    provider,
    sharePct,
    monthlyVolume: money(monthlyVolume),
    monthlyFees,
    label: fee.label,
  }
}

export function calculateCosts(rawInput: Partial<CalculatorInput>): CalculatorResult {
  const input = normaliseCalculatorInput(rawInput)
  const platform = platformById(input.platformId)
  const competitorPlan = selectCompetitorPlan(platform, input)
  const recommendedPlan = mtpPlanForUsers(input.users)

  const planMonthly = competitorPlan.monthlyGbp * (platform.perUserPricing ? input.users : 1)
  const planAnnual = (competitorPlan.annualGbp ?? competitorPlan.monthlyGbp * 12)
    * (platform.perUserPricing ? input.users : 1)
  const competitorMonthlySubscription = converted(
    planMonthly + additionalUsersMonthly(platform, input.users),
    platform,
  )
  const competitorAnnualSubscription = converted(
    planAnnual + additionalUsersMonthly(platform, input.users) * 12,
    platform,
  )
  const competitorCardFees = cardFeeFor(
    platform.cardFee,
    input.monthlyCardVolume,
    input.averageInvoiceValue,
  )

  // BNPL (Klarna and Clearpay) is merchant opt-in, off by default, and only
  // available on invoices of £1,000+. BNPL volume does not count toward card-tier volume.
  const bnplProviders = [
    bnplProviderResult('klarna', input.bnplSharePct, input.monthlyCardVolume, input.averageInvoiceValue),
    bnplProviderResult('clearpay', input.clearpaySharePct, input.monthlyCardVolume, input.averageInvoiceValue),
  ]
  const bnplMonthlyVolume = money(Math.min(
    bnplProviders.reduce((sum, item) => sum + item.monthlyVolume, 0),
    input.monthlyCardVolume,
  ))
  const bnplMonthlyFees = money(bnplProviders.reduce((sum, item) => sum + item.monthlyFees, 0))
  const bnplEligible = bnplMonthlyVolume > 0
  const ourCardVolume = Math.max(0, input.monthlyCardVolume - bnplMonthlyVolume)
  const ourTier = mtpCardTierFor(ourCardVolume)
  const ourCardFees = cardFeeFor(
    { ...ourTier.tier, label: '', sourceUrl: '' },
    ourCardVolume,
    input.averageInvoiceValue,
  )

  const competitorMonthlyCardFees = money(competitorCardFees.fee)
  const ourMonthlyCardFees = money(ourCardFees.fee + bnplMonthlyFees)
  const competitorMonthlyTotal = money(competitorMonthlySubscription + competitorMonthlyCardFees)
  const ourMonthlyTotal = money(recommendedPlan.monthlyGbp + ourMonthlyCardFees)
  const competitorAnnualTotal = money(competitorAnnualSubscription + competitorMonthlyCardFees * 12)
  const ourAnnualTotal = money(recommendedPlan.annualGbp + ourMonthlyCardFees * 12)
  const monthlySaving = money(competitorMonthlyTotal - ourMonthlyTotal)

  const cardNotes = [
    platform.cardNote,
    platform.cardFee?.label,
    MTP_CARD_FEE_LABEL,
  ].filter(Boolean)
  const activeBnpl = bnplProviders.filter((item) => item.monthlyFees > 0)
  if (activeBnpl.length > 0) {
    cardNotes.push(
      activeBnpl.map((item) => `${item.label}; BNPL volume is excluded from the card-tier volume.`).join(' '),
    )
  } else if (input.bnplSharePct > 0 || input.clearpaySharePct > 0) {
    cardNotes.push('BNPL is only available on invoices of £1,000 or more, so the BNPL share is ignored at this average invoice value.')
  }
  if (platform.usdToGbp) {
    cardNotes.push(`Jobber USD converted at an illustrative £1 = $${(1 / platform.usdToGbp).toFixed(3)} rate.`)
  }
  if (competitorCardFees.fixedExcluded || ourCardFees.fixedExcluded) {
    cardNotes.push('Enter an average invoice value to include per-transaction fixed fees.')
  }

  return {
    platform,
    competitorPlan,
    recommendedPlan,
    competitor: {
      monthlySubscription: money(competitorMonthlySubscription),
      monthlyCardFees: competitorMonthlyCardFees,
      monthlyTotal: competitorMonthlyTotal,
      annualSubscription: money(competitorAnnualSubscription),
      annualCardFees: money(competitorMonthlyCardFees * 12),
      annualTotal: competitorAnnualTotal,
    },
    ours: {
      monthlySubscription: recommendedPlan.monthlyGbp,
      monthlyCardFees: ourMonthlyCardFees,
      monthlyTotal: ourMonthlyTotal,
      annualSubscription: recommendedPlan.annualGbp,
      annualCardFees: money(ourMonthlyCardFees * 12),
      annualTotal: ourAnnualTotal,
    },
    monthlySaving,
    annualSaving: money(competitorAnnualTotal - ourAnnualTotal),
    savingPct: competitorMonthlyTotal > 0 ? money(monthlySaving / competitorMonthlyTotal * 100) : null,
    fixedFeesExcluded: competitorCardFees.fixedExcluded || ourCardFees.fixedExcluded,
    cardFeeNote: cardNotes.join(' '),
    ourCardTier: ourTier,
    bnpl: {
      sharePct: money(bnplProviders.reduce((sum, item) => sum + item.sharePct, 0)),
      eligible: bnplEligible,
      monthlyVolume: bnplMonthlyVolume,
      monthlyFees: bnplMonthlyFees,
      providers: bnplProviders,
    },
  }
}

export interface FeatureComparisonRow {
  label: string
  ours: FeatureSupport
  theirs: FeatureSupport
  note?: string
}

const YES_TRIAL = '14-day free trial'
const FEATURE_ROWS: Array<{ label: string; ours: FeatureSupport; values: Record<PlatformId, FeatureSupport>; note?: string }> = [
  { label: 'Flat business price', ours: 'yes', values: { tradify: 'no', powered_now: 'no', fergus: 'no', servicem8: 'yes', jobber: 'no', none: 'unknown' }, note: 'ServiceM8 paid plans include unlimited users; its free plan is single-user.' },
  { label: 'AI quoting', ours: 'yes', values: { tradify: 'unknown', powered_now: 'partial', fergus: 'unknown', servicem8: 'yes', jobber: 'unknown', none: 'no' } },
  { label: 'Branded customer portal', ours: 'yes', values: { tradify: 'yes', powered_now: 'yes', fergus: 'unknown', servicem8: 'partial', jobber: 'unknown', none: 'no' } },
  { label: 'Customer AI chat', ours: 'yes', values: { tradify: 'unknown', powered_now: 'unknown', fergus: 'unknown', servicem8: 'unknown', jobber: 'unknown', none: 'no' } },
  { label: 'Certificates', ours: 'partial', values: { tradify: 'unknown', powered_now: 'yes', fergus: 'unknown', servicem8: 'partial', jobber: 'unknown', none: 'no' }, note: 'My Trade Portal includes AI-assisted EICR drafts and C1/C2 remedial quotes on Pro and Team. A competent electrician must review and issue them. Other certificate types are not included.' },
  { label: 'Deposits / partial payments', ours: 'no', values: { tradify: 'yes', powered_now: 'yes', fergus: 'unknown', servicem8: 'yes', jobber: 'unknown', none: 'no' } },
  { label: 'Offline mode', ours: 'partial', values: { tradify: 'unknown', powered_now: 'yes', fergus: 'unknown', servicem8: 'unknown', jobber: 'unknown', none: 'yes' }, note: 'My Trade Portal supports recent-job viewing and queued job edits. AI, payments and uploads require a connection.' },
  { label: 'Review requests', ours: 'yes', values: { tradify: 'unknown', powered_now: 'partial', fergus: 'unknown', servicem8: 'unknown', jobber: 'unknown', none: 'no' } },
  { label: 'Accounting sync', ours: 'yes', values: { tradify: 'yes', powered_now: 'yes', fergus: 'unknown', servicem8: 'yes', jobber: 'unknown', none: 'no' } },
]

export function featureComparison(platformId: PlatformId): FeatureComparisonRow[] {
  return FEATURE_ROWS.map((row) => ({
    label: row.label,
    ours: row.ours,
    theirs: row.values[platformId],
    note: row.note,
  }))
}

export function trialTerms(platformId: PlatformId): string {
  return platformId === 'none' ? 'Not applicable' : YES_TRIAL
}

export function calculatorQuery(input: CalculatorInput): URLSearchParams {
  const query = new URLSearchParams({
    platform: input.platformId,
    users: String(input.users),
    volume: String(input.monthlyCardVolume),
    invoice: String(input.averageInvoiceValue),
    jobs: String(input.monthlyJobs),
  })
  if (input.planId) query.set('competitor_plan', input.planId)
  if (input.bnplSharePct > 0) query.set('bnpl', String(input.bnplSharePct))
  if (input.clearpaySharePct > 0) query.set('bnpl_clearpay', String(input.clearpaySharePct))
  return query
}

export function inputFromQuery(query: URLSearchParams): CalculatorInput {
  return normaliseCalculatorInput({
    platformId: query.get('platform') as PlatformId | null ?? undefined,
    planId: query.get('competitor_plan') ?? undefined,
    users: Number(query.get('users') ?? 1),
    monthlyCardVolume: Number(query.get('volume') ?? 0),
    averageInvoiceValue: Number(query.get('invoice') ?? 0),
    monthlyJobs: Number(query.get('jobs') ?? 100),
    bnplSharePct: Number(query.get('bnpl') ?? 0),
    clearpaySharePct: Number(query.get('bnpl_clearpay') ?? 0),
  })
}

export function subscribeQuery(input: CalculatorInput, result: CalculatorResult): URLSearchParams {
  const query = calculatorQuery(input)
  query.set('plan', result.recommendedPlan.key)
  query.set('interval', 'month')
  query.set('source', 'cost_calculator')
  return query
}
