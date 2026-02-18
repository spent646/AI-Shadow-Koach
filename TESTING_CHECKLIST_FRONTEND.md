# Quick Start: Testing Frontend UX Improvements

## Prerequisites
- Backend server running on port 8000
- Node.js and npm installed

## Start the Frontend

```bash
cd frontend
npm run dev
```

The dev server will start on `http://localhost:5173`

## Testing Checklist

### 1. Layout & Responsiveness
- [ ] Open browser to `http://localhost:5173`
- [ ] Verify 2-column layout on wide screen
- [ ] Resize browser window below 1200px width
- [ ] Verify layout switches to 1 column
- [ ] Check that Parking Lot and Transcript stay full-width

### 2. Parking Lot
- [ ] Verify Parking Lot panel appears at top
- [ ] Click collapse arrow - verify it collapses/expands
- [ ] Refresh page - verify collapse state persists

### 3. Start Audio & Generate Results
- [ ] Click "Start Audio" button
- [ ] Verify audio starts (check backend logs)
- [ ] Let some transcript accumulate (speak or play audio)
- [ ] Choose a tool (e.g., "Socratic Question")
- [ ] Select lookback time (try 3 minutes)
- [ ] Click "Run" button
- [ ] Verify result appears in the panel

### 4. Test Lookback Options
- [ ] Open lookback dropdown on any tool
- [ ] Verify options: 1, 3, 5, 10, 15, 20, 30 minutes
- [ ] Try running analysis with 30 minutes
- [ ] Verify no errors

### 5. Test Speaker Labels
- [ ] Check speaker dropdown shows:
  - "All"
  - "Speaker A (Mic)"
  - "Speaker B (Loopback)"
- [ ] Look for legend text: "A = Mic (you) | B = Loopback"
- [ ] Run analysis and check result shows speaker labels like "Speaker A (Mic)"

### 6. Test Parking Lot Feature
- [ ] Generate a result in any tool
- [ ] Click "📌 Park" button on a result card
- [ ] Verify item appears in Parking Lot at top
- [ ] Check parked item shows:
  - Tool type badge (colored)
  - Timestamp
  - Full content
  - Copy and ✕ buttons
- [ ] Click Copy button - verify JSON copied to clipboard
- [ ] Click ✕ button - verify item removed
- [ ] Park another item
- [ ] Refresh page
- [ ] Verify parked item persists

### 7. Test Collapse/Expand
- [ ] Click any tool panel header (or arrow icon)
- [ ] Verify panel collapses (only header visible)
- [ ] Click again - verify panel expands
- [ ] Collapse multiple panels
- [ ] Refresh page
- [ ] Verify collapsed state persists for all panels

### 8. Test Drag-and-Drop Reordering
- [ ] Hover over drag handle (⋮⋮) on left of panel header
- [ ] Click and drag a panel to new position
- [ ] Verify panels reorder in real-time
- [ ] Try dragging panels in 2-column layout
- [ ] Drop panel in different positions (top, middle, bottom)
- [ ] Refresh page
- [ ] Verify panel order persists

### 9. Test Result Card Actions
For each result card, verify:
- [ ] Copy button copies result JSON to clipboard
- [ ] ✕ button removes result from list
- [ ] Park button adds item to Parking Lot
- [ ] All buttons show visual feedback on hover

### 10. Test Multiple Tools
- [ ] Run "Socratic Question" - verify speaker labels
- [ ] Run "Fact-Check" - verify speaker labels in claims
- [ ] Run "Good Faith" - verify "Speaker A (Mic)" format
- [ ] Run "Steelman" - verify speaker labels
- [ ] Run "Fallacy" - verify speaker labels in issues
- [ ] Run "Change Mind" - verify speaker labels

### 11. Test Transcript Panel
- [ ] Verify Transcript panel stays at bottom
- [ ] Verify it's full-width regardless of tool panel layout
- [ ] Verify collapse/expand still works
- [ ] Check speaker colors: A (green), B (blue)
- [ ] Check speaker labels: [MIC], [LOOP]

### 12. Test localStorage Persistence
- [ ] Arrange panels in custom order
- [ ] Collapse some panels
- [ ] Park several items
- [ ] Refresh page (F5)
- [ ] Verify all state persists:
  - Panel order
  - Collapsed states
  - Parked items
  - Parking Lot collapse state

### 13. Test Clear Functions
- [ ] Generate multiple results in a tool
- [ ] Click "Clear All" button
- [ ] Verify all results removed from that tool
- [ ] Verify parked items remain in Parking Lot

### 14. Edge Cases
- [ ] Try dragging while a panel is collapsed
- [ ] Try parking the same result multiple times
- [ ] Try running analysis with no transcript (should show error)
- [ ] Collapse all panels and verify layout
- [ ] Test with narrow screen (mobile size)

## Expected Behavior Summary

✅ **Layout:** 2 columns on wide, 1 column on narrow
✅ **Collapse:** Panels remember collapsed state
✅ **Drag-Drop:** Panel order persists after refresh
✅ **Lookback:** Options 1-30 minutes work
✅ **Speaker Labels:** Show "A (Mic)" and "B (Loopback)" everywhere
✅ **Parking Lot:** Items persist and can be managed

## Common Issues

**Panel won't drag:**
- Make sure you're grabbing the ⋮⋮ handle specifically

**State not saving:**
- Check browser localStorage is enabled
- Not in private/incognito mode

**Build errors:**
- Run `npm run build` to check for TypeScript errors
- Check console for runtime errors

**Backend errors:**
- Verify backend is running on port 8000
- Check backend logs for analysis errors
- Verify audio is actually capturing

## Screenshots to Take

1. Wide layout (2 columns)
2. Narrow layout (1 column)
3. Parking Lot with items
4. Drag handle while dragging
5. Collapsed panel
6. Result card with all buttons
7. Lookback dropdown showing 30 min
8. Speaker dropdown showing labels

## Performance Notes

- Drag-and-drop should be smooth (60fps)
- Panel collapse should be instant
- No lag when parking items
- LocalStorage operations should be imperceptible

## Browser Compatibility

Test in:
- [ ] Chrome/Edge (Chromium)
- [ ] Firefox
- [ ] Safari (if on Mac)

All modern browsers support:
- CSS Grid
- localStorage
- Drag events
- Modern ES6+ features

## Done!

If all tests pass, the implementation is complete and ready for production use.

For any issues, check:
1. Browser console for errors
2. Network tab for failed requests
3. localStorage in DevTools
4. Backend logs for analysis errors
