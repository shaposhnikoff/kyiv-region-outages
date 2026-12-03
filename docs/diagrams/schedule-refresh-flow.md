# Schedule refresh flow

```mermaid
flowchart TD
    Cron[Five-minute Actions schedule or manual run] --> Current[Read current Pages JSON]
    Current --> Dtek[Read DTEK HTML through Chromium]
    Dtek --> Valid{Complete schedule for Kyiv today?}
    Valid -->|Yes| Compare[Compare the candidate with the current JSON]
    Valid -->|No| Telegram[Read public Telegram timeline]
    Telegram --> Fallback{Complete dated post for all groups?}
    Fallback -->|Yes| Compare
    Fallback -->|No| Keep[Keep published JSON and report failure]
    Compare --> Publish{Eligible changed content or freshness renewal?}
    Publish -->|Yes| Site[Deploy one JSON file to Pages]
    Publish -->|No| Existing[Keep the current publication]
    Compare -->|Conflicting fallback or rollback| Keep
```
