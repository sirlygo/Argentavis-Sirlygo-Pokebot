from . import text_coloring as tc # This imports from another module in the same package.
import discord

def pretty_listen(message):
  """
  Pretty-print a discord message to the console.
  include the member, channel, and role color.
  """
  member_col = getattr(message.author, "color", discord.Colour.default())
  #check for default uncolored users.
  if member_col == discord.Colour.default():
    #render them as white instead of black.
    m_col = tc.W
  else:
    m_col = tc.new(member_col.r, member_col.g, member_col.b)
  c_col = tc.new(255,82,197) if not getattr(message.channel, "nsfw", False) else tc.R
  channel_name = getattr(message.channel, "name", None) or "DM"
  print(f'in {c_col}{channel_name}, {m_col}{message.author.name}{tc.W}:')
  print(message.content)
  