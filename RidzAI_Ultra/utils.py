from duckduckgo_search import DDGS

def live_search(query):
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=3))
            if results:
                return "\n".join([r['body'] for r in results])
            return "No live info found."
    except Exception as e:
        return f"Search offline. Error: {e}"