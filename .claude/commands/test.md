Validate the codesearch system by running the following checks in order. Report the result of each step. Stop and report if any step fails.

1. Check that the package is installed:
   ```
   python -c "import codesearch; print('OK')"
   ```

2. Check database connectivity:
   ```
   python -c "
   from codesearch.db import get_conn, ensure_schema
   conn = get_conn()
   ensure_schema(conn)
   cur = conn.cursor()
   cur.execute('SELECT count(*) FROM code_chunks')
   print(f'DB OK: {cur.fetchone()[0]} chunks indexed')
   conn.close()
   "
   ```

3. Check Ollama embedding endpoint:
   ```
   python -c "
   from codesearch.embedder import embed_texts
   result = embed_texts(['test query'])
   print(f'Embedding OK: {len(result[0])}-dim vector')
   "
   ```

4. Run a test semantic search (direct DB):
   ```
   codesearch search "function definition" --local --limit 3
   ```

5. Check project registry:
   ```
   codesearch projects
   ```

6. If the API server is configured, check its health:
   ```
   python -c "
   from codesearch.api_client import api_health
   try:
       result = api_health()
       print(f'API OK: {result}')
   except Exception as e:
       print(f'API not reachable (this is fine in local-only mode): {e}')
   "
   ```

Report a summary of what is working and what is not.
