create table if not exists public.chat_sessions (
  user_id uuid primary key references auth.users (id) on delete cascade,
  messages jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now()
);

alter table public.chat_sessions enable row level security;

drop policy if exists "Users can manage their own chat session" on public.chat_sessions;
create policy "Users can manage their own chat session"
  on public.chat_sessions
  for all
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

grant select, insert, update, delete on public.chat_sessions to authenticated;

notify pgrst, 'reload schema';
