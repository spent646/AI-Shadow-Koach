# Live Socratic Coach - Quick Start

## What's New

**"Ask the Coach"** panel with two features:

1. **Socratic Questions Feed** (left) - Auto-generated steering questions
2. **Q&A Chat** (right) - Ask questions about the conversation

## How to Use

### Starting the App

```powershell
.\launch.ps1
```

Then open http://localhost:8000

### Using the Socratic Questions Feed

1. **Start Audio** and begin speaking
2. Watch questions appear automatically in the left panel
3. **Pin** (📍) important questions to keep them at top
4. **Dismiss** (✕) questions you don't need
5. The **"Best Next Question"** banner shows your top pinned question (or highest priority)

### Asking Questions

1. Type in the input box: "What assumptions am I making?"
2. Hit **Enter** or click **Send**
3. Get a truth-focused answer grounded in your recent conversation

## Question Priority

- 🔴 **HIGH** - Critical issues (logic flaws, dodged questions, unclear terms)
- 🟠 **MEDIUM** - Moderate concerns
- 🟢 **LOW** - Minor observations

## Tips

- **Pin questions** you want to revisit
- **Dismiss** questions to declutter
- Pinned/dismissed state resets when you reload the page
- Questions are generated every ~5-10 seconds during conversation
- Q&A uses last 60 seconds of transcript for context

## Testing Checklist

- [ ] Questions appear after starting audio
- [ ] Pin button works (📍 → 📌)
- [ ] Dismiss button removes questions
- [ ] Best question banner updates when you pin
- [ ] Q&A input accepts Enter key
- [ ] Coach answers appear with context indicator
- [ ] 4 panels show substantive Socratic questions

## Files Changed

- `backend/llm_provider.py` - Enhanced prompting + Q&A method
- `backend/main.py` - New `/coach/ask` endpoint
- `backend/ui.html` - New UI section + JavaScript + CSS

## Troubleshooting

**No questions appearing?**
- Make sure you've started speaking
- Wait 5-10 seconds for first analysis
- Check browser console for errors

**Q&A not working?**
- Ensure Gemini API key is set in environment
- Check that conversation has accumulated enough transcript
- Look for error messages in the chat

**UI looks broken?**
- Hard refresh the page (Ctrl+Shift+R)
- Clear browser cache
- Check browser console for JavaScript errors
