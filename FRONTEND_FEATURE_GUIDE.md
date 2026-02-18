# AI Shadow Coach - Frontend Feature Guide

## Quick Reference for New Features

### 1. Tool Panel Layout

```
┌─────────────────────────────────────────────────────┐
│  🏠 AI Shadow Coach            [Start/Stop Audio]   │
├─────────────────────────────────────────────────────┤
│                                                     │
│  📌 Parking Lot (3)                            [▼]  │
│  ├─ [Socratic Question] "Why do you think..." 📋 ✕  │
│  ├─ [Fact-Check] "Claim: ..." 📋 ✕                  │
│  └─ [Fallacy] "Ad Hominem: ..." 📋 ✕                │
│                                                     │
├─────────────────┬───────────────────────────────────┤
│  ⋮⋮ Socratic [▼]│  ⋮⋮ Fact-Check [▼]               │
│  Lookback: [5▼] │  Lookback: [10▼]                  │
│  Speaker: [A▼]  │  Speaker: [All▼]                  │
│  [Run] [Clear]  │  [Run] [Clear]                    │
│  Legend: A=Mic  │  Legend: A=Mic | B=Loop           │
│  ┌────────────┐ │  ┌────────────┐                   │
│  │ Result 1   │ │  │ Result 1   │                   │
│  │ 📌 📋 ✕    │ │  │ 📌 📋 ✕    │                   │
│  └────────────┘ │  └────────────┘                   │
├─────────────────┼───────────────────────────────────┤
│  ⋮⋮ Good Faith  │  ⋮⋮ Steelman                      │
├─────────────────┼───────────────────────────────────┤
│  ⋮⋮ Fallacy     │  ⋮⋮ Change Mind                   │
└─────────────────┴───────────────────────────────────┘
│  Transcript (100 lines)                        [▼]  │
│  [Scrollable transcript content...]                 │
└─────────────────────────────────────────────────────┘
```

### 2. Panel Controls

**Drag Handle (⋮⋮)**
- Located on the left side of each panel header
- Click and drag to reorder panels
- Order persists after page refresh

**Collapse Toggle (▼/▶)**
- Click anywhere on the panel header or the arrow icon
- Collapsed panels only show the header
- State persists in localStorage

**Lookback Dropdown**
- Options: 1, 3, 5, 10, 15, 20, 30 minutes
- Determines how far back to analyze transcript

**Speaker Filter**
- Options: All, Speaker A (Mic), Speaker B (Loopback)
- A = Your microphone input
- B = System audio / loopback

### 3. Result Card Actions

Each result card has up to 3 buttons:

```
┌─────────────────────────────────────┐
│  [Timestamp] Lookback: 5m  Speaker: A│
│                                      │
│  [Result content here...]            │
│                                      │
│              [📌 Park] [📋 Copy] [✕] │
└─────────────────────────────────────┘
```

- **📌 Park**: Move/copy item to Parking Lot
- **📋 Copy**: Copy result JSON to clipboard
- **✕**: Remove this result

### 4. Parking Lot

**Purpose:** Save important items for later reference

**Features:**
- Located at the top, above all tool panels
- Collapsible to save screen space
- Shows count of parked items in header
- Each parked item displays:
  - Source tool type badge
  - Timestamp
  - Full rendered content
  - Copy and Remove buttons
- Persists across page refreshes

**Usage:**
1. Run any analysis tool
2. Find a result you want to keep
3. Click "📌 Park" button
4. Item appears in Parking Lot
5. Original result stays in tool panel (can be removed separately)

### 5. Speaker Labels

**Throughout the UI:**
- Dropdowns show: "Speaker A (Mic)" and "Speaker B (Loopback)"
- Results display: "Speaker A (Mic)" not just "A"
- Legend visible in each panel: "A = Mic (you) | B = Loopback"

**In Results:**
- Socratic: "Speaker: A (Mic)"
- Fact-Check: "Speaker: B (Loopback) | Verifiability: High"
- Good Faith: "Speaker A (Mic): Honesty Score: 8/10"
- Steelman: "Speaker B (Loopback): Steelman: ..."
- Fallacy: "Ad Hominem (Speaker A (Mic))"
- Change Mind: "Speaker A (Mic): Core Claim: ..."

### 6. Responsive Behavior

**Wide Screens (>1200px):**
- 2 columns of tool panels
- Parking Lot full width
- Transcript full width

**Narrow Screens (≤1200px):**
- 1 column of tool panels
- Everything stacks vertically
- Parking Lot full width
- Transcript full width

### 7. Keyboard & Accessibility

**Drag and Drop:**
- Mouse: Click and drag the ⋮⋮ handle
- Keyboard: Focus panel, use arrow keys to reorder

**Collapse/Expand:**
- Click header or arrow icon
- Keyboard: Tab to header, press Enter

## localStorage Keys

Your preferences are automatically saved:

- **toolOrder**: Panel arrangement
- **collapsedPanels**: Which panels are collapsed
- **parkingLotItems**: Saved parked items
- **parkingLotCollapsed**: Parking Lot collapse state

To reset: Open browser DevTools → Application → Local Storage → Clear

## Tips & Best Practices

1. **Prioritize Tools**: Drag your most-used tools to the top-left
2. **Save Important Items**: Use Parking Lot for items you want to reference across sessions
3. **Collapse Unused Tools**: Keep UI clean by collapsing tools you're not actively using
4. **Adjust Lookback**: Start with shorter windows (3-5 min) for real-time coaching
5. **Speaker Filtering**: Use when debugging or focusing on one participant
6. **Copy Results**: Use Copy button to share insights or save to external notes

## Troubleshooting

**Panels won't drag:**
- Make sure you're dragging the ⋮⋮ handle, not other parts of the header

**State not persisting:**
- Check browser localStorage is enabled
- Check for private/incognito mode (may not persist)

**Layout looks wrong:**
- Try refreshing the page
- Check browser window width (responsive breakpoint at 1200px)
- Clear localStorage and reload if needed

**Parked items show [object Object]:**
- This shouldn't happen with current implementation
- If it does, clear localStorage and re-park items
