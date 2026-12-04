# Schedule refresh flow

```mermaid
flowchart TD
    Cron[Five-minute Actions schedule or manual run] --> Stage[Copy the site page files into the Pages folder]
    Stage --> Current[Read current Pages JSON]
    Current --> Dtek[Read DTEK HTML through Chromium]
    Dtek --> Valid{Complete schedule for Kyiv today?}
    Valid -->|Yes| Compare[Compare the candidate with the current JSON]
    Valid -->|No| Telegram[Read public Telegram timeline]
    Telegram --> Fallback{Complete dated post for all groups?}
    Fallback -->|Yes| Compare
    Fallback -->|No| Keep[Keep published JSON and report failure]
    Compare --> Publish{Eligible changed content or freshness renewal?}
    Publish -->|Yes| Site[Deploy the page and the JSON file to Pages]
    Site --> Browser[Browser page reads the JSON feed and draws the table]
    Publish -->|No| Existing[Keep the current publication]
    Compare -->|Conflicting fallback or rollback| Keep
```
