# Draft for the owner to send: Geological Survey of Queensland, access to report files

Status: draft, not sent. The owner sends it (or edits it first); a session never contacts
a publisher. Queensland's document adapter stays "in progress" until there is an answer.

**To:** Geological Survey of Queensland, GSQ Open Data Portal support (address from the
portal's contact page)

**Subject:** Programmatic access to open-file report files on the GSQ Open Data Portal

Hello,

I run the Abandoned Mines Atlas (drksci.com/dossier-ama), a non-commercial public index
of Australian mine sites built from open government data, with each record attributed and
linked back to its publisher.

The portal's catalogue API works well for us and we use it as documented. We would like
to read the report files it lists for sites of historical interest (starting with the
Palmer River goldfield), to index the maps and plans inside them and link them to the
right mine records. Our automated requests for the files themselves are refused: the
storage URLs in the API return "AccessDenied", and the portal's download route returns a
bot challenge. We have not tried to get around either.

Could you tell us:

1. Is there a sanctioned way to download report files programmatically: a bulk download,
   read access to the storage bucket, or an allow-listed client?
2. What request rate would you like us to keep to? We plan one request every two seconds
   at most, during Australian night hours, with caching so nothing is fetched twice.
3. What are the terms for open-file company reports specifically: may copies or extracts
   (for example a cropped plan with attribution and a link to your record) be republished,
   or only linked to? The catalogue labels these records CC BY 4.0, and we want to be sure
   that covers the company-authored content before we show any of it.

We identify ourselves in the User-Agent and are happy to use any identifier you prefer.

Thank you,
[name, contact]
