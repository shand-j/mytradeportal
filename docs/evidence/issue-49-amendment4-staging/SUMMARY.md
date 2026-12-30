# Amendment 4 EICR staging-integration evidence

Generated: 2026-12-30T11:01:11Z
Target API: https://api-staging-402432f9.up.railway.app
Environment: staging
Account type: synthetic Pro tenant created via `POST /auth/signup`

## Synthetic account

- Tenant slug: `kimi-certificate-evidence-ltd-566c53`
- Tenant ID: `dc2084b8-841a-46a1-b76d-c6dda7e591fe`
- User ID: `1f8ed80e-4f4e-4628-bd6b-d0d0b99dd051`
- User email: redacted; account created for this evidence run only

## Journey exercised

1. `POST /auth/signup` — create synthetic Pro tenant and obtain bearer token
2. `POST /contacts` — create synthetic client
3. `POST /jobs` — create completed EICR job
4. `POST /certificates/draft` — AI-draft EICR from dictated transcript with C1/C2 observations
5. `GET /quotes/{remedial_quote_id}` — verify linked remedial quote is draft and has lines
6. `PATCH /certificates/{id}` — complete inspection date, extent, limitations, supply, circuit and overall assessment
7. `POST /certificates/{id}/issue` — competent-person attestation and issue
8. `GET /certificates/{id}/pdf` — download tenant-branded A4 PDF
9. Cross-tenant `GET /certificates/{id}` — expect 404 tenant isolation

## Assertions checked

- Draft certificate status is `draft` and standard is `BS 7671:2018+A4:2026`
- AI metadata contains `source_transcript`
- C1/C2 observations present and overall assessment is `unsatisfactory`
- Remedial quote is auto-created, status `draft`, linked via `certificate_id` in `extra_data`
- Issued certificate number starts with `EICR-`
- PDF response is `application/pdf`, starts with `%PDF` and contains `/Type /Page`
- Cross-tenant read returns 404

## Limitations and remaining gates

- This evidence exercises the server-side PDF export (`GET /certificates/{id}/pdf`) that the mobile share/export action relies on. The native iOS share-sheet UI itself (PR #606 `Share.share` path) requires physical-device verification under CERTIFICATE-REVIEW-021/#464.
- Electrician comparison of the A4 output against the official IET model form is tracked under CERTIFICATE-REVIEW-021 and remains a human gate.

## Request/response summary

### POST /auth/signup
- Timestamp: 2026-12-30T11:01:08Z
- Status: `201`
- Response time: 519 ms
- Request body:
  ```json
  {
    "business_name": "Kimi Certificate Evidence Ltd",
    "full_name": "Kimi Runner",
    "email": "kimi-cert-evidence-1798628468@example.com",
    "password": "<REDACTED>",
    "phone": "07700900000",
    "plan_key": "pro",
    "interval": "month",
    "terms_accepted": true
  }
  ```
- Response preview:
  ```json
  {
    "access_token": "<REDACTED_BEARER_TOKEN>",
    "token_type": "bearer",
    "tenant_slug": "kimi-certificate-evidence-ltd-566c53",
    "user": {
      "id": "1f8ed80e-4f4e-4628-bd6b-d0d0b99dd051",
      "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
      "email": "kimi-cert-evidence-1798628468@example.com",
      "full_name": "Kimi Runner",
      "role": "admin",
      "is_active": true,
      "phone": null,
      "invite_pending": false,
      "created_at": "2026-12-30T11:01:08.727472",
      "updated_at": "2026-12-30T11:01:08.727484"
    }
  }
  ```

### POST /contacts
- Timestamp: 2026-12-30T11:01:09Z
- Status: `201`
- Response time: 199 ms
- Request body:
  ```json
  {
    "name": "Synthetic Certificate Client",
    "email": "synthetic-client@example.com",
    "phone": "07700900001",
    "address": "1 Synthetic Road, London, SW1A 1AA"
  }
  ```
- Response preview:
  ```json
  {
    "id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
    "name": "Synthetic Certificate Client",
    "email": "synthetic-client@example.com",
    "phone": "07700900001",
    "address": "1 Synthetic Road, London, SW1A 1AA",
    "postcode": null,
    "notes": null,
    "preferred_contact_method": null,
    "property_type": null,
    "bedrooms": null,
    "parking_notes": null,
    "access_notes": null,
    "avatar_url": null,
    "created_at": "2026-12-30T11:01:08.989570",
    "updated_at": "2026-12-30T11:01:08.989578",
    "has_account": false,
    "badges": [],
    "auto_badges": [],
    "badge_overrides": {},
    "reminder_preferences": null,
    "is_blocked": false,
    "blocked_at": null,
    "blocked_reason": null,
    "first_name": "Synthetic",
    "last_name": "Certificate Client"
  }
  ```

### POST /jobs
- Timestamp: 2026-12-30T11:01:09Z
- Status: `201`
- Response time: 228 ms
- Request body:
  ```json
  {
    "contact_id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "title": "EICR inspection",
    "description": "Periodic inspection for synthetic staging evidence.",
    "status": "completed"
  }
  ```
- Response preview:
  ```json
  {
    "id": "7e0c6f82-96dc-45a3-9892-947fdc6c154d",
    "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
    "contact_id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "quote_id": null,
    "title": "EICR inspection",
    "description": "Periodic inspection for synthetic staging evidence.",
    "status": "scheduled",
    "scheduled_start": null,
    "scheduled_end": null,
    "completed_at": null,
    "notes": null,
    "measurements": [],
    "assigned_user_id": "1f8ed80e-4f4e-4628-bd6b-d0d0b99dd051",
    "address": "1 Synthetic Road, London, SW1A 1AA",
    "postcode": null,
    "assigned_to": "Kimi Runner",
    "photos": [],
    "media_assets": [],
    "created_at": "2026-12-30T11:01:09.176196",
    "updated_at": "2026-12-30T11:01:09.176205",
    "customer": {
      "id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
      "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
      "name": "Synthetic Certificate Client",
      "email": "synthetic-client@example.com",
      "phone": "07700900001",
      "address": "1 Synthetic Road, London, SW1A 1AA",
      "postcode": null,
      "notes": null,
      "preferred_contact_method": null,
      "property_type": null,
      "bedrooms": null,
      "parking_notes": null,
      "access_notes": null,
      "avatar_url": null,
      "created_at": "2026-12-30T11:01:08.989570",
      "updated_at": "2026-12-30T11:01:08.989578",
      "has_account": false,
      "badges": [],
      "auto_badges": [],
      "badge_overrides": {},
      "reminder_preferences": null,
      "is_blocked": false,
      "blocked_at": null,
      "blocked_reason": null,
      "first_name": "Synthetic",
      "last_name": "Certificate Client"
    }
  }
  ```

### POST /certificates/draft
- Timestamp: 2026-12-30T11:01:09Z
- Status: `201`
- Response time: 441 ms
- Request body:
  ```json
  {
    "job_id": "7e0c6f82-96dc-45a3-9892-947fdc6c154d",
    "transcript": "Circuit 1 has no RCD protection, code C2. Circuit 2 has exposed live parts, code C1."
  }
  ```
- Response preview:
  ```json
  {
    "id": "dc46d649-d7d8-46eb-bb51-1a21aba95d5b",
    "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
    "job_id": "7e0c6f82-96dc-45a3-9892-947fdc6c154d",
    "contact_id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "source_media_id": null,
    "remedial_quote_id": "2b65761a-6da4-4e66-8c67-30492f977faa",
    "remedial_quote_error": null,
    "certificate_number": null,
    "standard": "BS 7671:2018+A4:2026",
    "status": "draft",
    "payload": {
      "client_name": "",
      "client_address": "",
      "installation_address": "",
      "inspection_date": null,
      "inspector_name": "",
      "qualification_reference": "",
      "extent": "",
      "limitations": "",
      "overall_assessment": "unsatisfactory",
      "next_inspection_date": null,
      "supply_details": "",
      "observations": [
        {
          "code": "C2",
          "description": "Circuit 1 has no RCD protection, code C2.",
          "circuit_reference": "Circuit 1",
          "location": "",
          "remedial_action": ""
        },
        {
          "code": "C1",
          "description": "Circuit 2 has exposed live parts, code C1.",
          "circuit_reference": "Circuit 2",
          "location": "",
          "remedial_action": ""
        }
      ],
      "circuits": [],
      "notes": "Deterministic provider draft; all unconfirmed fields require review."
    },
    "ai_metadata": {
      "model": "certificate-double",
      "provider": "deterministic",
      "review_required": true,
      "source_transcript": "Circuit 1 has no RCD protection, code C2. Circuit 2 has exposed live parts, code C1.",
      "photo_observations": [],
      "remedial_pricing_review_required": true
    },
    "generation_error": null,
    "issued_by_id": null,
    "issued_by_name": null,
    "issued_at": null,
    "signature_attestation": null,
    "created_at": "2026-12-30T11:01:09.445932",
    "updated_at": "2026-12-30T11:01:09.665404"
  }
  ```

### GET /quotes/2b65761a-6da4-4e66-8c67-30492f977faa
- Timestamp: 2026-12-30T11:01:09Z
- Status: `200`
- Response time: 154 ms
- Response preview:
  ```json
  {
    "id": "2b65761a-6da4-4e66-8c67-30492f977faa",
    "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
    "contact_id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "title": "Remedial work required from EICR observations:\nC2: Circuit 1 has no RCD protecti",
    "description": "Remedial work required from EICR observations:\nC2: Circuit 1 has no RCD protection, code C2..\nC1: Circuit 2 has exposed live parts, code C1..",
    "notes": null,
    "status": "draft",
    "subtotal": "620.00",
    "vat_rate": "0.00",
    "vat_amount": "0.00",
    "total": "620.00",
    "valid_until": null,
    "approved_at": null,
    "sent_at": null,
    "accepted_dates": [],
    "line_items": [
      {
        "id": "76c2d35a-411a-4245-9fa6-8126c56a84ed",
        "description": "Complete the electrical installation work",
        "quantity": "1.00",
        "unit_price": "620.0000",
        "unit": "ea",
        "total": "620.0000",
        "ai_generated": true
      },
      {
        "id": "c29473fc-284c-4f2f-ae7b-3a16274fe281",
        "description": "C1: Circuit 2 has exposed live parts, code C1. \u2014 pricing requires review",
        "quantity": "1.00",
        "unit_price": "0.0000",
        "unit": "ea",
        "total": "0.0000",
        "ai_generated": false
      }
    ],
    "bill_of_quantities": null,
    "quote_request_id": null,
    "created_at": "2026-12-30T11:01:09.595863",
    "updated_at": "2026-12-30T11:01:09.671248",
    "customer": {
      "id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
      "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
      "name": "Synthetic Certificate Client",
      "email": "synthetic-client@example.com",
      "phone": "07700900001",
      "address": "1 Synthetic Road, London, SW1A 1AA",
      "postcode": null,
      "notes": null,
      "preferred_contact_method": null,
      "property_type": null,
      "bedrooms": null,
      "parking_notes": null,
      "access_notes": null,
      "avatar_url": null,
      "created_at": "2026-12-30T11:01:08.989570",
      "updated_at": "2026-12-30T11:01:08.989578",
      "has_account": false,
      "badge
  ... (truncated; see responses.json)
  ```

### PATCH /certificates/dc46d649-d7d8-46eb-bb51-1a21aba95d5b
- Timestamp: 2026-12-30T11:01:10Z
- Status: `200`
- Response time: 217 ms
- Request body:
  ```json
  {
    "payload": {
      "client_name": "Synthetic Certificate Client",
      "client_address": "1 Synthetic Road, London, SW1A 1AA",
      "installation_address": "1 Synthetic Road, London, SW1A 1AA",
      "inspection_date": "2026-12-29",
      "inspector_name": "Kimi Runner",
      "qualification_reference": "CPS-STAGING-001",
      "extent": "Whole installation, all final circuits",
      "limitations": "No access above fixed loft insulation",
      "overall_assessment": "unsatisfactory",
      "next_inspection_date": null,
      "supply_details": "TN-C-S, 100A supply",
      "observations": [
        {
          "code": "C2",
          "description": "Circuit 1 has no RCD protection in a location requiring supplementary earthing.",
          "circuit_reference": "Circuit 1",
          "location": "Kitchen",
          "remedial_action": "Install RCD protection to circuit 1."
        },
        {
          "code": "C1",
          "description": "Exposed live parts present on circuit 2 accessory.",
          "circuit_reference": "Circuit 2",
          "location": "Hallway",
          "remedial_action": "Isolate supply and replace damaged accessory immediately."
        }
      ],
      "circuits": [
        {
          "circuit_reference": "Circuit 1",
          "description": "Kitchen sockets",
          "protective_device": "RCBO",
          "rating_amps": "32",
          "zs_ohms": "0.45",
          "insulation_resistance_megohms": "500",
          "polarity_verified": true,
          "rcd_trip_ms": "22",
          "notes": "Verified by reviewer"
        }
      ],
      "notes": "Synthetic staging evidence; all values must be verified on site."
    }
  }
  ```
- Response preview:
  ```json
  {
    "id": "dc46d649-d7d8-46eb-bb51-1a21aba95d5b",
    "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
    "job_id": "7e0c6f82-96dc-45a3-9892-947fdc6c154d",
    "contact_id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "source_media_id": null,
    "remedial_quote_id": "2b65761a-6da4-4e66-8c67-30492f977faa",
    "remedial_quote_error": null,
    "certificate_number": null,
    "standard": "BS 7671:2018+A4:2026",
    "status": "draft",
    "payload": {
      "client_name": "Synthetic Certificate Client",
      "client_address": "1 Synthetic Road, London, SW1A 1AA",
      "installation_address": "1 Synthetic Road, London, SW1A 1AA",
      "inspection_date": "2026-12-29",
      "inspector_name": "Kimi Runner",
      "qualification_reference": "CPS-STAGING-001",
      "extent": "Whole installation, all final circuits",
      "limitations": "No access above fixed loft insulation",
      "overall_assessment": "unsatisfactory",
      "next_inspection_date": null,
      "supply_details": "TN-C-S, 100A supply",
      "observations": [
        {
          "code": "C2",
          "description": "Circuit 1 has no RCD protection in a location requiring supplementary earthing.",
          "circuit_reference": "Circuit 1",
          "location": "Kitchen",
          "remedial_action": "Install RCD protection to circuit 1."
        },
        {
          "code": "C1",
          "description": "Exposed live parts present on circuit 2 accessory.",
          "circuit_reference": "Circuit 2",
          "location": "Hallway",
          "remedial_action": "Isolate supply and replace damaged accessory immediately."
        }
      ],
      "circuits": [
        {
          "circuit_reference": "Circuit 1",
          "description": "Kitchen sockets",
          "protective_device": "RCBO",
          "rating_amps": "32",
          "zs_ohms": "0.45",
          "insulation_resistance_megohms": "500",
          "polarity_verified": true,
          "rcd_trip_ms": "22",
          "notes": "Verified by reviewer"
        }
      ],
      "notes": "Synthetic staging evidence; all values must be ve
  ... (truncated; see responses.json)
  ```

### POST /certificates/dc46d649-d7d8-46eb-bb51-1a21aba95d5b/issue
- Timestamp: 2026-12-30T11:01:10Z
- Status: `200`
- Response time: 188 ms
- Request body:
  ```json
  {
    "signer_name": "Kimi Runner",
    "attestation": "I have verified this report against the inspection, test results and current BS 7671 requirements."
  }
  ```
- Response preview:
  ```json
  {
    "id": "dc46d649-d7d8-46eb-bb51-1a21aba95d5b",
    "tenant_id": "dc2084b8-841a-46a1-b76d-c6dda7e591fe",
    "job_id": "7e0c6f82-96dc-45a3-9892-947fdc6c154d",
    "contact_id": "726e9a96-5cee-4d25-b3ec-3d24b2b591b8",
    "source_media_id": null,
    "remedial_quote_id": "2b65761a-6da4-4e66-8c67-30492f977faa",
    "remedial_quote_error": null,
    "certificate_number": "EICR-E8EE33BB",
    "standard": "BS 7671:2018+A4:2026",
    "status": "issued",
    "payload": {
      "client_name": "Synthetic Certificate Client",
      "client_address": "1 Synthetic Road, London, SW1A 1AA",
      "installation_address": "1 Synthetic Road, London, SW1A 1AA",
      "inspection_date": "2026-12-29",
      "inspector_name": "Kimi Runner",
      "qualification_reference": "CPS-STAGING-001",
      "extent": "Whole installation, all final circuits",
      "limitations": "No access above fixed loft insulation",
      "overall_assessment": "unsatisfactory",
      "next_inspection_date": null,
      "supply_details": "TN-C-S, 100A supply",
      "observations": [
        {
          "code": "C2",
          "description": "Circuit 1 has no RCD protection in a location requiring supplementary earthing.",
          "circuit_reference": "Circuit 1",
          "location": "Kitchen",
          "remedial_action": "Install RCD protection to circuit 1."
        },
        {
          "code": "C1",
          "description": "Exposed live parts present on circuit 2 accessory.",
          "circuit_reference": "Circuit 2",
          "location": "Hallway",
          "remedial_action": "Isolate supply and replace damaged accessory immediately."
        }
      ],
      "circuits": [
        {
          "circuit_reference": "Circuit 1",
          "description": "Kitchen sockets",
          "protective_device": "RCBO",
          "rating_amps": "32",
          "zs_ohms": "0.45",
          "insulation_resistance_megohms": "500",
          "polarity_verified": true,
          "rcd_trip_ms": "22",
          "notes": "Verified by reviewer"
        }
      ],
      "notes": "Synthetic staging evidence; all value
  ... (truncated; see responses.json)
  ```

### GET /certificates/dc46d649-d7d8-46eb-bb51-1a21aba95d5b/pdf
- Timestamp: 2026-12-30T11:01:10Z
- Status: `200`
- Response time: 188 ms
- Response: <2888 bytes binary>

### POST /auth/signup
- Timestamp: 2026-12-30T11:01:11Z
- Status: `201`
- Response time: 595 ms
- Request body:
  ```json
  {
    "business_name": "Kimi Isolation Check Ltd",
    "full_name": "Kimi Isolator",
    "email": "kimi-cert-isolation-1798628470@example.com",
    "password": "<REDACTED>",
    "phone": "07700900002",
    "plan_key": "pro",
    "interval": "month",
    "terms_accepted": true
  }
  ```
- Response preview:
  ```json
  {
    "access_token": "<REDACTED_BEARER_TOKEN>",
    "token_type": "bearer",
    "tenant_slug": "kimi-isolation-check-ltd-dbcc3c",
    "user": {
      "id": "57a39e58-7538-4c0e-a4f7-591ad6ac9ef9",
      "tenant_id": "0331eea6-19c6-4b09-8d67-18eb3adb0af3",
      "email": "kimi-cert-isolation-1798628470@example.com",
      "full_name": "Kimi Isolator",
      "role": "admin",
      "is_active": true,
      "phone": null,
      "invite_pending": false,
      "created_at": "2026-12-30T11:01:10.801691",
      "updated_at": "2026-12-30T11:01:10.801699"
    }
  }
  ```

### GET /certificates/dc46d649-d7d8-46eb-bb51-1a21aba95d5b
- Timestamp: 2026-12-30T11:01:11Z
- Status: `404`
- Note: Tenant isolation check from a separate synthetic tenant
- Response preview:
  ```json
  {
    "detail": "Certificate not found"
  }
  ```
