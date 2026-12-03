import os
from supabase import acreate_client, AsyncClient

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://dntqgvxgoedjnkohzpan.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImRudHFndnhnb2Vkam5rb2h6cGFuIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzAzMjQxMTMsImV4cCI6MjA4NTkwMDExM30.urriGgvSj9ldjcKbZ5CY9aeFZ7f-VenLY2ceaNtuVX8")

_supabase_client: AsyncClient | None = None

async def get_supabase() -> AsyncClient:
    global _supabase_client
    if _supabase_client is None:
        _supabase_client = await acreate_client(SUPABASE_URL, SUPABASE_KEY)
    return _supabase_client
