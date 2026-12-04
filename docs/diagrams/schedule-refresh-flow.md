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
    Compare --> Publish{Telegram repeats the published DTEK day?}
    Publish -->|No| Site[Deploy the page and the new JSON file to Pages]
    Publish -->|Yes| Existing[Deploy the page with the current JSON unchanged]
    Site --> Browser[Browser page reads the JSON feed and draws the table]
    Existing --> Browser
    Compare -->|Conflicting fallback or rollback| Keep
```
