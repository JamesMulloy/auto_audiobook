# Connecting language models and voices

You can make an audiobook without setting up any connections. Folio uses a local parser and assigns Mesmer voices on import. The two optional connection types are independent.

| To change | Start here | Where to use it |
| --- | --- | --- |
| Who speaks and how a line is delivered | Connections → Add connection → Analyze text | Script → Analyze |
| Who performs each part | Connections → Add connection → Generate speech | Voice library or Voice cast |
| All voices at once | Voice cast → Recast all | Choose a collection or a single voice |

Save the connection and select **Test**. A language test sends a short invented line and checks for usable casting notes. A speech test asks the first voice on the list for a fresh sample. Testing a paid connection can cost money. Trying a new provider on one chapter first helps catch voice IDs, unsupported language choices and usage limits.

## Signed-in tools

Folio can use an existing signed-in CLI for text analysis. Sign in outside Folio with the provider's own program. The app does not ask you to copy session tokens or cookies.

- **ChatGPT** uses the installed [Codex CLI](https://developers.openai.com/codex/noninteractive/) in ephemeral, read-only mode. Use `codex login` and select ChatGPT. Check `codex login status`. Folio requires a positive ChatGPT login status. [OpenAI documents the difference between sign-in methods](https://developers.openai.com/codex/auth/).
- **Claude Code** uses the installed [Claude Code CLI](https://code.claude.com/docs/en/headless) in restricted print mode with tools disabled. Use `claude auth login`, then `claude auth status --text`. Folio checks for a recognized account login.
- Leave the model blank for the CLI default. If a feature flag is unrecognized, check the CLI version and update it through the provider. Plan eligibility, sign-in method, rate limits, and any separately enabled overage billing still apply.

A subscription works here only when the provider supports that use through its CLI and your account. Access to a chat product alone does not guarantee access to its speech API. Use **Local command** for other tools that accept a prompt or text on standard input and support automated use.

## Local servers

- **Ollama** uses `http://127.0.0.1:11434`. Start Ollama, download a language model and use **Find models**. With a blank model, Folio picks the first downloaded local model for that analysis run. Cloud models are excluded. The final request releases the model from memory to make room for speech. Ollama must be running when you analyze.
- **LM Studio** uses `http://127.0.0.1:1234/v1` by default. Start the server and select the exact model ID.
- **Local OpenAI-compatible** works for servers exposing chat completions or audio speech. Set the base URL including the API version. For example, with `http://127.0.0.1:8000/v1`, the speech route is `http://127.0.0.1:8000/v1/audio/speech`. Enter voice IDs exactly as the server expects them. Folio asks for WAV, then normalizes the returned audio locally.

## API keys

| Provider | Text | Speech | Configuration |
| --- | --- | --- | --- |
| OpenAI | Yes | Yes | Use an OpenAI API key and the appropriate model ID. [API billing](https://developers.openai.com/api/docs/quickstart) and [speech guide](https://developers.openai.com/api/docs/guides/text-to-speech/) |
| Anthropic | Yes | — | Use a [Messages API](https://platform.claude.com/docs/en/api/messages) model |
| Gemini | Yes | Yes | Specify a model ID and, for [speech](https://ai.google.dev/gemini-api/docs/speech-generation), the exact preset voice names |
| ElevenLabs | — | Yes | Use **Find voices** or enter [voice IDs](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) from the account |
| OpenRouter | Yes | — | Use the full provider/model ID |
| OpenAI-compatible | Yes | Yes | Provide the versioned base URL. Chat uses `/chat/completions` and speech uses `/audio/speech` |

Model lists can include incompatible models. Check that a model supports the selected task. Use **Custom HTTP** if a model requires a different route, parameter names or response structure.

## Custom HTTP

Use a trusted HTTPS endpoint, or HTTP for localhost. Enter the full POST URL. The key goes in the selected header. For a bearer token use `Authorization` and the prefix `Bearer ` including the final space. For an API-key header choose its exact name and leave the prefix empty. Keys belong in the password field. Templates, command arguments and URLs are stored as regular text.

Folio replaces placeholders in JSON string values after parsing the JSON. Quotes and newlines in book text stay inside the string. A language request can use this template.

~~~json
{
  "model": "{{model}}",
  "messages": [{"role": "user", "content": "{{prompt}}"}],
  "stream": false
}
~~~

For a chat-completions response, set **Response text field** to `choices.0.message.content`. For a plain text response leave it empty. Return the answer as requested in Folio’s prompt, with one row per requested number.

~~~json
{"lines":[[1,"Narrator","neutral","natural",1],[2,"Nell","curious","soft",0.92]]}
~~~

A speech request can look like this.

~~~json
{
  "model": "{{model}}",
  "speaker": "{{voice}}",
  "input": "{{text}}",
  "direction": "{{instructions}}",
  "language": "{{language}}"
}
~~~

Return a complete audio file or put base64 audio in a JSON field. Leave **Base64 audio field** blank for raw output. A nonzero **Raw PCM rate** indicates little-endian, signed 16-bit mono samples at that rate. For WAV, MP3 and FLAC use zero. Services that require polling, proprietary authentication, streaming events or transformations need a local adapter.

## Local command

Choose a trusted executable. For a script choose its interpreter and pass the absolute script path using **Arguments**, a JSON array such as `["C:\\Models\\adapter.py"]`. Arguments are fixed. Book text never becomes shell syntax. Each call starts the program in a temporary folder. Use a persistent local server for a large model that would be slow to load for every line.

| Mode | Standard input | Standard output |
| --- | --- | --- |
| Analyze text | One UTF-8 JSON object containing `model`, `prompt` and `text` | The JSON answer requested in the prompt |
| Generate speech | One UTF-8 JSON object containing `model`, `voice`, `text`, `instructions` and `language` | Audio bytes for one line |

Select **Send plain text to the program** to send only the analysis prompt or speech text. In that mode the command itself must select its model and voice. Write diagnostics to standard error. A saved API key is available as `AUDIOBOOK_API_KEY`. The program runs with your account’s permissions.

## Privacy and recovery

- Folio encrypts saved keys with Windows DPAPI for the current user. Changing an endpoint requires re-entering or removing the key. Do not put secrets in model names, command arguments, request templates or URLs.
- Model discovery sends a request to the configured endpoint. Analysis sends selected passages with nearby context, the book and chapter titles, and relevant cast information. Speech receives the line to perform and supported direction. External services apply their own retention and billing policies.
- Work is serialized. Stop waits for the current request or recording to finish. A completed analysis batch or line is saved immediately. Resume the same action after fixing a service or quota problem. An interrupted network request can still count against a provider’s allowance.
- Renaming a connection retains finished takes. Changing the model or endpoint can invalidate unlocked takes. Lock performances you want to keep. Changed roles and dictionary entries affect new recordings. The app never silently substitutes another connection.
