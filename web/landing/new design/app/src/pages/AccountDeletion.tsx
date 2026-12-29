import LegalPage from '@/components/legal/LegalPage'
import content from '@/content/legal/account-deletion.md?raw'

export default function AccountDeletion() {
  return (
    <LegalPage
      title="Account deletion"
      description="How to delete your My Trade Portal account, what is deleted, what is retained, and how long it takes."
      content={content}
    />
  )
}
