"""Bible study app for phone and desktop.

Install:  pip install "flet[all]==1.1.4"
Run:      flet run bible_app.py
"""
import asyncio
import json
import re

import flet as ft
import httpx

# ---------- Data ----------
BOOKS = [
    ('Genesis', 50), ('Exodus', 40), ('Leviticus', 27), ('Numbers', 36), ('Deuteronomy', 34),
    ('Joshua', 24), ('Judges', 21), ('Ruth', 4), ('1 Samuel', 31), ('2 Samuel', 24),
    ('1 Kings', 22), ('2 Kings', 25), ('1 Chronicles', 29), ('2 Chronicles', 36), ('Ezra', 10),
    ('Nehemiah', 13), ('Esther', 10), ('Job', 42), ('Psalms', 150), ('Proverbs', 31),
    ('Ecclesiastes', 12), ('Song of Solomon', 8), ('Isaiah', 66), ('Jeremiah', 52),
    ('Lamentations', 5), ('Ezekiel', 48), ('Daniel', 12), ('Hosea', 14), ('Joel', 3), ('Amos', 9),
    ('Obadiah', 1), ('Jonah', 4), ('Micah', 7), ('Nahum', 3), ('Habakkuk', 3), ('Zephaniah', 3),
    ('Haggai', 2), ('Zechariah', 14), ('Malachi', 4), ('Matthew', 28), ('Mark', 16), ('Luke', 24),
    ('John', 21), ('Acts', 28), ('Romans', 16), ('1 Corinthians', 16), ('2 Corinthians', 13),
    ('Galatians', 6), ('Ephesians', 6), ('Philippians', 4), ('Colossians', 4),
    ('1 Thessalonians', 5), ('2 Thessalonians', 3), ('1 Timothy', 6), ('2 Timothy', 4),
    ('Titus', 3), ('Philemon', 1), ('Hebrews', 13), ('James', 5), ('1 Peter', 5), ('2 Peter', 3),
    ('1 John', 5), ('2 John', 1), ('3 John', 1), ('Jude', 1), ('Revelation', 22),
]
GUIDES = [{'title': 'Forgiveness',
  'aliases': ['forgive', 'forgiving'],
  'passage': 'Matthew 18:21-35',
  'meaning': 'Jesus tells a story about someone who receives great mercy but refuses to show mercy '
             'to another person. The story asks us to consider how the mercy we receive shapes the '
             'way we treat others.',
  'notes': ['Peter’s question about how often to forgive introduces the parable.',
            'Compare the size of the two debts and the servants’ responses.',
            'Read Matthew 18:15-20 for the preceding teaching on addressing harm within the '
            'community.'],
  'lesson': {'title': 'Practice mercy',
             'body': 'Reflect on a time you received mercy and how that experience might shape a '
                     'choice you face.',
             'apply': ['Where do I find forgiveness difficult?',
                       'What could a wise next step look like?']},
  'related': [{'ref': 'Ephesians 4:32',
               'why': 'Connects forgiving one another with the forgiveness received in Christ.'},
              {'ref': 'Luke 17:3-4',
               'why': 'Places forgiveness alongside correction and repentance.'}]},
 {'title': 'God’s care in Psalm 23',
  'aliases': ['psalm 23', 'psalms 23', 'gods care', 'comfort', 'shepherd'],
  'passage': 'Psalms 23',
  'meaning': 'The psalm pictures God as a shepherd who provides and guides. Even when the speaker '
             'walks through danger, God’s presence gives comfort.',
  'notes': ['Trace the movement from quiet pastures to danger and then to a meal.',
            'Notice when the speaker shifts from talking about God to speaking directly to God.',
            'Compare how the selected translations describe the valley in verse 4.'],
  'lesson': {'title': 'Notice God’s presence',
             'body': 'Read the psalm slowly and identify one image that speaks to your '
                     'circumstances.',
             'apply': ['Which picture of care stands out to me?',
                       'What would it look like to express that trust in prayer?']},
  'related': [{'ref': 'John 10:11-18',
               'why': 'Jesus uses the image of a good shepherd who lays down his life for the '
                      'sheep.'},
              {'ref': 'Ezekiel 34:11-16',
               'why': 'God describes seeking and caring for scattered sheep.'}]},
 {'title': 'God’s love',
  'aliases': ['love', 'gods love', 'john 3:16'],
  'passage': 'John 3:16-21',
  'meaning': 'John connects God’s love for the world with the giving of his Son. The passage '
             'invites people to trust him and describes coming into the light.',
  'notes': ['Read John 3:1-15 for the conversation with Nicodemus.',
            'Follow how the passage moves from love and salvation to the images of light and '
            'darkness.',
            'Compare how the selected translations express belief in verse 16.'],
  'lesson': {'title': 'Respond to God’s love',
             'body': 'Consider how the passage connects belief with the way a person responds to '
                     'the light.',
             'apply': ['What does this passage say God does first?',
                       'How might trust shape one decision this week?']},
  'related': [{'ref': 'Romans 5:6-8',
               'why': 'Paul describes Christ’s death as a demonstration of God’s love.'},
              {'ref': '1 John 4:7-12',
               'why': 'Connects God’s love with the call to love one another.'}]}]


def add_guide(title, aliases, passage, meaning, notes, lesson, body, apply, related):
    GUIDES.append({"title": title, "aliases": aliases.split(", "), "passage": passage,
                   "meaning": meaning, "notes": notes, "lesson": {"title": lesson, "body": body, "apply": apply},
                   "related": [{"ref": r, "why": w} for r, w in related]})


add_guide("Prayer and fasting", "prayer, pray, praying, fasting, fast, prayer & fasting", "Matthew 6:5-18",
    "Jesus teaches that prayer and fasting are for God, not for impressing people.",
    ["The Lord’s Prayer moves from God’s name and kingdom to daily needs.", "Jesus says “when you fast”, and warns against making a show of it."],
    "Seek God sincerely", "Set aside quiet time to pray honestly. If you fast, take your health into account and ask a doctor if unsure.",
    ["When can I pray without distraction?", "What am I asking God for, and why?"],
    [("Isaiah 58:6-9", "The fasting God values includes justice and care for others."), ("Philippians 4:6-7", "Bring worries to God with thanks.")])
add_guide("Sexual immorality", "sexual purity, purity, lust, adultery, fornication", "1 Corinthians 6:12-20",
    "Paul teaches that the body belongs to the Lord, and calls believers to flee sexual immorality.",
    ["Paul answers slogans people used to excuse their behaviour.", "The body is described as a temple of the Holy Spirit."],
    "Honor God with your body", "Grace is offered to those who turn to God. Guard what draws you into temptation and seek trusted support.",
    ["What situations should I avoid?", "Who can I talk to honestly?"],
    [("1 Thessalonians 4:3-7", "Connects holiness with self-control."), ("1 John 1:9", "Promises forgiveness to those who confess.")])
add_guide("Hope", "hopeless, hopeful", "Romans 5:1-11",
    "Christian hope rests on God’s love, and can grow even through hardship.",
    ["Paul links suffering, endurance, character and hope.", "The death of Christ is given as proof of God’s love."],
    "Hold on to hope", "Hope does not deny pain. It trusts that God is still at work.",
    ["Where do I need hope?", "What has God already done that I can remember?"],
    [("Jeremiah 29:10-14", "A promise to a people in exile."), ("Lamentations 3:21-26", "Hope in the middle of grief.")])
add_guide("Repentance", "repent, repenting, confession", "Psalm 51:1-17",
    "Repentance is turning back to God with honesty about sin and trust in his mercy.",
    ["The heading of the psalm links it to David after his sin with Bathsheba.", "David asks for a clean heart, not only relief from guilt."],
    "Turn around", "Name the wrong, receive mercy, and take a practical step to put things right.",
    ["What do I need to confess?", "Is there someone I should make amends with?"],
    [("Acts 3:19", "Repentance brings refreshing."), ("Luke 15:11-24", "A father welcomes his returning son.")])
add_guide("Second coming of Jesus", "second coming, return of jesus, return of christ, rapture, end times", "1 Thessalonians 4:13-18",
    "Paul comforts believers with the promise that the Lord will return and the dead in Christ will rise.",
    ["The passage was written to encourage grieving people.", "Christians differ on the order of end-time events."],
    "Be ready", "Live faithfully now rather than trying to work out dates.",
    ["How does Jesus’ return affect my priorities?", "Who needs this comfort?"],
    [("Matthew 24:36-44", "No one knows the day or hour."), ("Acts 1:9-11", "Jesus will return as he was seen to go.")])
add_guide("Sermon on the Mount", "sermon on mount, beatitudes", "Matthew 5:1-16",
    "Jesus describes the character of people who belong to God’s kingdom. The sermon runs from Matthew 5 to 7.",
    ["The Beatitudes call surprising people blessed.", "Salt and light picture a visible, useful witness."],
    "Live as salt and light", "Choose one quality Jesus names and practise it this week.",
    ["Which Beatitude challenges me most?", "Where can my actions point others to God?"],
    [("Matthew 6:25-34", "Trust God instead of worrying."), ("Matthew 7:24-27", "Build on the rock by doing what Jesus says.")])
add_guide("Leadership", "leader, leaders, leading", "Mark 10:35-45",
    "Jesus teaches that greatness in his kingdom means serving others.",
    ["James and John ask for places of honor.", "Jesus contrasts his way with rulers who dominate people."],
    "Lead by serving", "Use whatever influence you have for the good of those you lead.",
    ["Whom do I serve through my role?", "Where am I seeking status?"],
    [("1 Peter 5:1-4", "Shepherd willingly, as an example."), ("Exodus 18:17-23", "Share the load with trustworthy people.")])
add_guide("Faith", "believe, trust", "Hebrews 11:1-6",
    "Faith is confident trust in God, including in what we cannot yet see.",
    ["The chapter goes on to give examples of people who acted on faith."], "Act on trust", "Take one step that shows you trust God.",
    ["Where is trusting God hard for me?"], [("James 2:14-26", "Living faith shows in action."), ("Proverbs 3:5-6", "Trust the Lord with all your heart.")])
add_guide("Salvation", "saved, grace, born again", "Ephesians 2:1-10",
    "Salvation is God’s gift of grace, received through faith, leading to a life of good works.",
    ["Paul contrasts the old life with new life in Christ."], "Receive the gift", "Give thanks, and let good works flow from grace.",
    ["Am I trying to earn what is given?"], [("John 3:16-17", "God sent his Son to save."), ("Romans 10:9-13", "Call on the name of the Lord.")])
add_guide("Holy Spirit", "spirit, holy ghost, fruit of the spirit", "Galatians 5:16-26",
    "Life led by the Spirit produces a changed character.",
    ["Paul contrasts works of the flesh with the fruit of the Spirit."], "Walk by the Spirit", "Ask for help to grow in one part of the fruit.",
    ["Which fruit do I most need?"], [("John 14:15-27", "Jesus promises a Helper."), ("Acts 2:1-4", "The Spirit comes at Pentecost.")])
add_guide("Worry and peace", "worry, anxiety, anxious, peace, fear", "Philippians 4:4-9",
    "Paul encourages bringing concerns to God and filling the mind with what is good.",
    ["Paul wrote this letter while imprisoned."], "Pray about it", "Turn a worry into a prayer. Lasting anxiety also deserves help from a trusted person or professional.",
    ["What can I hand to God today?"], [("Matthew 6:25-34", "God knows our needs."), ("1 Peter 5:7", "Cast your cares on him.")])
add_guide("Marriage", "husband, wife, family", "Ephesians 5:21-33",
    "Marriage is described in terms of mutual reverence, sacrificial love and respect. Churches differ on how to apply the roles.",
    ["The section opens with submitting to one another.", "It never gives permission for abuse."], "Love sacrificially", "Choose one caring action for your spouse or family.",
    ["How can I show love and respect?"], [("Genesis 2:18-25", "The beginning of marriage."), ("1 Corinthians 13:4-7", "What love looks like.")])
add_guide("Giving and money", "money, giving, tithe, tithing, wealth", "2 Corinthians 9:6-15",
    "Giving is to be willing and cheerful, not forced.",
    ["Paul is collecting help for believers in need."], "Give with a glad heart", "Plan what you can give honestly and responsibly.",
    ["What shapes how I give?"], [("1 Timothy 6:6-10", "Contentment and the love of money."), ("Malachi 3:8-12", "A call to Israel about tithes.")])
add_guide("Suffering", "trials, pain, hardship, grief", "James 1:2-12",
    "Trials can produce endurance, and God gives wisdom to those who ask.",
    ["This does not mean that pain itself is good."], "Ask for wisdom", "Be honest with God and let others support you.",
    ["Who can walk with me through this?"], [("Psalm 34:17-19", "God is near the brokenhearted."), ("Romans 8:18-28", "Present suffering and future glory.")])

# ----- Character and attitudes -----
add_guide("Patience", "patience, patient, waiting, wait", "James 5:7-11",
    "James encourages patience while waiting for the Lord, using the farmer, the prophets and Job as examples.",
    ["A farmer cannot hurry the rains or the harvest.", "Job’s endurance is paired with a reminder that the Lord is compassionate and merciful."],
    "Wait well", "Choose one situation where you are waiting, and ask God for steadiness instead of hurrying.",
    ["What am I finding hard to wait for?", "How can I use this time well?"],
    [("Psalms 27:13-14", "Waiting on the Lord with courage."), ("Romans 8:22-25", "Hope that waits for what is not yet seen.")])
add_guide("Anger", "anger, angry, wrath, temper, bitterness", "Ephesians 4:25-32",
    "Paul says anger need not lead to sin, and urges believers to replace bitterness and harsh words with kindness and forgiveness.",
    ["Paul does not say never to feel anger, but warns about what anger can grow into.", "The passage also covers honesty and the way we speak."],
    "Pause before you respond", "When anger rises, pause, name what is behind it and choose a calm response. If anger leads you to harm others, talk to a trusted person or counselor.",
    ["What usually triggers my anger?", "Who do I need to make peace with?"],
    [("Proverbs 15:1-4", "A gentle answer turns away anger."), ("James 1:19-20", "Be quick to listen and slow to speak and to anger.")])
add_guide("Humility and pride", "humility, humble, pride, proud, arrogance", "Philippians 2:1-11",
    "Paul points to Christ, who gave up status to serve, as the pattern for how believers treat one another.",
    ["Verses 6-11 are often read as an early hymn about Christ.", "Humility here means valuing others, not thinking poorly of yourself."],
    "Put others first", "Look for one way to value someone else’s interests above your own today.",
    ["Where does pride show up in me?", "Whom can I serve quietly?"],
    [("James 4:6-10", "God opposes the proud but gives grace to the humble."), ("Luke 18:9-14", "An honest tax collector is contrasted with a self-righteous man.")])
add_guide("Gratitude", "gratitude, thankful, thankfulness, thanksgiving, grateful, thanks", "Psalms 100",
    "The psalm calls everyone to worship God with thanksgiving because the Lord is good and faithful.",
    ["The psalm is short and moves from invitation to reasons.", "Verse 3 gives the basis: God made us and we belong to him."],
    "Give thanks", "Write down three things you are thankful for today and thank God for them.",
    ["What have I been taking for granted?", "Who can I thank today?"],
    [("Colossians 3:15-17", "Let thankfulness shape everyday life."), ("Luke 17:11-19", "Only one of ten healed men returned to give thanks.")])
add_guide("Joy", "joy, rejoice, rejoicing, happiness, happy, glad", "John 15:9-17",
    "Jesus connects remaining in his love and keeping his commands with having complete joy.",
    ["The vine image comes just before this passage, in John 15:1-8.", "Joy is tied here to loving one another."],
    "Stay close to Jesus", "Joy in the Bible is more than a good mood. Notice where you sense it growing from your relationship with God.",
    ["When have I felt deep joy?", "What draws me closer to Jesus?"],
    [("Nehemiah 8:9-12", "The joy of the Lord is described as strength."), ("Psalms 16:5-11", "Joy is found in God’s presence.")])
add_guide("Wisdom", "wisdom, wise, understanding, discernment", "Proverbs 2:1-11",
    "The writer urges seeking wisdom like treasure, and says the Lord is the source of wisdom and understanding.",
    ["The passage is built on a long ‘if… then’ sentence.", "Wisdom is described as both a gift from God and something to pursue."],
    "Ask and seek", "Choose a decision you face, ask God for wisdom, and seek advice from people you trust.",
    ["Where do I need wisdom right now?", "Who gives me wise counsel?"],
    [("James 3:13-18", "Wisdom from above is shown in good conduct."), ("1 Kings 3:5-14", "Solomon asks God for an understanding heart.")])
add_guide("Courage", "courage, courageous, brave, bravery, strength, strong, bold, boldness", "Joshua 1:1-9",
    "God tells Joshua to be strong and courageous because he will be with him as he leads Israel into the land.",
    ["Joshua is taking over leadership after the death of Moses.", "Courage here is tied to God’s promise to be present and to following his law."],
    "Take a step", "Name one thing you are afraid of, and one small courageous step toward what is right.",
    ["What is God asking me to do that scares me?", "How does his presence change how I see it?"],
    [("Isaiah 41:10-13", "God promises to strengthen and help his people."), ("2 Timothy 1:6-9", "Timothy is reminded of a spirit of power, love and self-control.")])
add_guide("Contentment", "contentment, content, greed, covetousness, covet, envy, jealousy, comparison", "Philippians 4:10-13",
    "Paul says he has learned to be content whether he has little or plenty.",
    ["Paul writes from prison.", "Verse 13 about doing all things through Christ comes in the context of contentment, not achievement."],
    "Learn to be content", "Notice where comparison or wanting more steals your peace, and give thanks for what you have.",
    ["What do I envy, and why?", "What do I already have that I can thank God for?"],
    [("Luke 12:13-21", "A warning against greed in the parable of the rich fool."), ("Psalms 73:1-17", "The writer is troubled by envy until he turns to God.")])
add_guide("Honesty", "honesty, honest, truth, truthfulness, lying, lies, integrity", "Psalms 15",
    "The psalm asks who may live in God’s presence, and answers with people who live honestly, keep their word and treat others fairly.",
    ["The answer is a list of everyday character, not rituals.", "Verse 4 includes keeping a promise even when it costs."],
    "Tell the truth", "Look for one place where you have been less than honest, and take a step to put it right.",
    ["Where am I tempted to shade the truth?", "What would it cost me to be fully honest?"],
    [("Proverbs 12:17-22", "The Lord delights in people who deal truthfully."), ("Matthew 5:33-37", "Let your yes be yes and your no be no.")])
add_guide("Words and speech", "words, tongue, speech, gossip, slander, speaking, cursing", "James 3:1-12",
    "James says the tongue is small but powerful, and that it needs careful control because it can bless or curse.",
    ["Bits for horses and rudders for ships picture how small things steer big ones.", "James points out the inconsistency of blessing God and cursing people."],
    "Choose your words", "Before you speak today, ask whether it is true, kind and helpful.",
    ["What kind of speech do I fall into most easily?", "Whose words have built me up?"],
    [("Proverbs 18:20-21", "Words carry the power of life and death."), ("Matthew 12:33-37", "Words reveal what is in the heart.")])
add_guide("Perseverance", "perseverance, persevere, endurance, endure, keep going, dont give up, giving up, finishing", "Hebrews 12:1-13",
    "The writer urges believers to run with endurance, looking to Jesus, and to see hardship as God’s training.",
    ["Chapter 11’s list of faithful people leads into this passage.", "The ‘discipline’ in this passage includes training, like a father guiding a child."],
    "Keep going", "Pick one thing you are tempted to give up on, and take one small step today.",
    ["What is wearing me out?", "What encourages me to keep going?"],
    [("Galatians 6:9-10", "Do not grow weary of doing good."), ("2 Timothy 4:6-8", "Paul looks back on finishing the race.")])

# ----- Struggles and the inner life -----
add_guide("Loneliness", "loneliness, lonely, alone, abandoned, isolated", "Psalms 139:1-12",
    "The psalmist says that God knows him fully and is present everywhere, even in the dark.",
    ["The psalm moves from God knowing us, to God being near, to God seeing in darkness."],
    "Reach out", "Tell God honestly how you feel, then reach out to one person. If loneliness feels overwhelming, talk to someone you trust or a professional.",
    ["Who could I contact this week?", "How does knowing God is near change how I feel?"],
    [("Psalms 68:4-6", "God sets the lonely in families."), ("Hebrews 13:5-6", "God promises never to leave or forsake his people.")])
add_guide("Doubt", "doubt, doubts, doubting, unbelief, questions, skeptic", "John 20:24-31",
    "Thomas refuses to believe until he sees. Jesus meets him, shows him his wounds, and Thomas calls him Lord and God.",
    ["Jesus answers Thomas’s doubt by showing him the evidence.", "John explains in verses 30-31 why he wrote his Gospel."],
    "Bring your questions", "Write down your honest questions, and take them to God and to a thoughtful, trusted believer.",
    ["What am I unsure about?", "Who can I talk through it with?"],
    [("Mark 9:21-27", "A father says, ‘I believe; help my unbelief,’ and Jesus still helps."), ("Matthew 11:2-6", "John the Baptist asks whether Jesus is the one, and Jesus points to what he is doing.")])
add_guide("Temptation", "temptation, tempted, tempt, resisting temptation, self control, self-control", "Matthew 4:1-11",
    "After his baptism Jesus is tempted in the wilderness, and answers each temptation with Scripture.",
    ["Each time, Jesus replies with words from Deuteronomy.", "The devil also quotes Scripture, so context matters."],
    "Plan your way out", "Think about where you are most easily tempted and plan one practical step to avoid or resist it.",
    ["What situations make me most vulnerable?", "Who can I ask to help me?"],
    [("1 Corinthians 10:12-13", "God provides a way out of temptation."), ("Hebrews 4:14-16", "Jesus understands weakness and offers help.")])
add_guide("Spiritual warfare", "armor of god, armour of god, spiritual warfare, devil, satan, demons, spiritual battle", "Ephesians 6:10-18",
    "Paul urges believers to stand firm in God’s strength, picturing spiritual resources as a soldier’s armor.",
    ["Paul says the struggle is not against people but against spiritual forces.", "Each piece of armor, such as truth, faith and prayer, pictures a spiritual resource.", "Christians differ on how they understand spiritual warfare."],
    "Stand firm", "Choose one piece of armor, such as truth or prayer, and practise it this week.",
    ["Where do I feel under pressure to give in?", "Which resource do I most neglect?"],
    [("1 Peter 5:8-9", "Be alert and resist, firm in faith."), ("James 4:7-8", "Submit to God, resist the devil and draw near to God.")])
add_guide("Discouragement", "discouragement, discouraged, depression, depressed, despair, sad, sadness, downcast", "Psalms 42",
    "The psalmist speaks honestly about feeling downcast, talks to his own soul, and chooses to hope in God.",
    ["The psalm moves between longing, memory and hope without hiding the pain.", "Speaking to your own soul is part of how the psalmist copes."],
    "Bring it honestly to God", "Tell God exactly how you feel, and tell a trusted person too. Depression is a real health condition, and seeing a doctor or counselor is wise. If you ever think about harming yourself, contact emergency services or someone you trust right away.",
    ["Who can I be honest with this week?", "What reasons for hope can I remind myself of?"],
    [("1 Kings 19:1-18", "Worn-out Elijah is given food, rest and a gentle word from God."), ("Psalms 13", "A prayer of ‘how long?’ that ends in trust.")])
add_guide("Guilt and shame", "guilt, shame, condemnation, guilty, ashamed, no condemnation, regret", "Romans 8:1-11",
    "Paul says there is no condemnation for those who are in Christ Jesus, because the Spirit gives life.",
    ["The opening ‘therefore’ draws on the struggle with sin in Romans 7.", "Paul contrasts living by the flesh with living by the Spirit."],
    "Receive forgiveness", "Bring what weighs on you to God, accept forgiveness, and take a step to put right what you can.",
    ["What am I still carrying?", "What would it mean to believe I am forgiven?"],
    [("Psalms 103:8-14", "God removes our sins as far as east is from west."), ("Psalms 32:1-5", "Relief comes from confessing.")])
add_guide("Freedom from addiction", "addiction, addicted, addictions, bondage, freedom, drunkenness, alcohol, drinking, drugs, habits, stuck", "John 8:31-38",
    "Jesus says that everyone who sins is a slave to sin, and promises that the Son sets people free.",
    ["Freedom is linked to staying in Jesus’ teaching.", "The Bible treats the struggle as real, but not as the last word."],
    "Take a step toward freedom", "Change is rarely done alone. Talk to a trusted person, pastor, doctor or support group about what has a hold on you.",
    ["What has a hold on me?", "Who can I ask to walk with me?"],
    [("Galatians 5:1", "Christ has set us free for freedom."), ("Ephesians 5:15-21", "Be filled with the Spirit rather than drunk with wine.")])
add_guide("Rest", "rest, sabbath, tired, burnout, weary, exhaustion, resting", "Matthew 11:25-30",
    "Jesus invites tired and burdened people to come to him and find rest, describing himself as gentle and humble.",
    ["A yoke is a farming tool, so Jesus is describing a shared load.", "The invitation follows Jesus’ praise to the Father in verses 25-27."],
    "Receive rest", "Schedule real rest this week and bring your burdens to God. Ongoing exhaustion is worth discussing with a doctor.",
    ["What is wearing me out?", "What would real rest look like for me?"],
    [("Exodus 20:8-11", "The Sabbath command sets aside a regular day of rest."), ("Mark 2:23-28", "Jesus says the Sabbath was made for people.")])

# ----- Living it out -----
add_guide("Guidance and God’s will", "guidance, gods will, will of god, direction, decisions, decision, decision making", "Romans 12:1-2",
    "Paul urges believers to offer themselves to God and let their minds be renewed so they can discern what is good and pleasing to him.",
    ["The opening ‘therefore’ connects this to Paul’s teaching about God’s mercy in the earlier chapters.", "Discernment is described as growing from a renewed mind."],
    "Seek direction", "Pray, read Scripture, ask wise people, and take the next faithful step.",
    ["What decision am I facing?", "Who could give me wise counsel?"],
    [("Psalms 119:105", "God’s word is a lamp for the path."), ("Proverbs 11:14", "There is safety in many advisers.")])
add_guide("Identity in Christ", "identity, new creation, who am i, self worth, self-worth, worth, value, image of god, insecurity, chosen", "1 Peter 2:4-10",
    "Peter calls believers living stones, a chosen people and a royal priesthood who have received mercy.",
    ["Peter uses images that the Old Testament applied to Israel.", "Identity is described as something received, not earned."],
    "Remember who you are", "Choose one truth from this passage and remind yourself of it when you doubt your worth.",
    ["What do I believe about myself, and where did that come from?", "How does God describe me here?"],
    [("Psalms 139:13-18", "People are made with care by God."), ("Genesis 1:26-31", "People are made in God’s image.")])
add_guide("Loving your neighbor", "neighbor, neighbour, compassion, mercy, kindness, good samaritan, samaritan, serving, service, helping", "Luke 10:25-37",
    "Asked who his neighbor is, Jesus tells of a Samaritan who helps a wounded stranger when others pass by.",
    ["Jews and Samaritans were bitter rivals.", "Jesus turns the question from ‘who is my neighbor?’ to ‘who acted as a neighbor?’"],
    "Show mercy", "Look for someone near you who needs help and do one practical thing.",
    ["Whom do I tend to pass by?", "What is one small act of help I could do?"],
    [("Matthew 25:31-46", "Caring for people in need is linked to serving Christ."), ("1 John 3:16-18", "Love shows itself in action.")])
add_guide("Justice and the poor", "justice, injustice, poor, the poor, poverty, oppression, social justice, orphans, widows", "Micah 6:6-8",
    "The prophet says God wants justice, kindness and humility more than offerings.",
    ["The passage answers the question of what sacrifice would please God.", "Verse 8 summarizes what God requires: do justice, love kindness and walk humbly."],
    "Act justly", "Find one concrete way to help someone who is being overlooked or treated unfairly.",
    ["Who around me is being treated unfairly?", "What can I do with the influence I have?"],
    [("Amos 5:21-24", "God rejects worship that ignores justice."), ("Proverbs 31:8-9", "Speak up for those who cannot speak for themselves.")])
add_guide("Work and purpose", "work, working, job, career, calling, purpose, vocation, diligence", "Ecclesiastes 9:7-10",
    "The writer says to enjoy life as God’s gift and to put real effort into whatever work you find to do.",
    ["Ecclesiastes wrestles honestly with the limits and frustrations of work.", "The call to effort is set against the reality that life is short."],
    "Work for God", "Offer your work, however ordinary, to God, and do one task today with full attention and integrity.",
    ["What gives my work meaning?", "How could I work as if for God?"],
    [("Colossians 3:23-24", "Work wholeheartedly, as for the Lord."), ("Genesis 2:15", "Work is part of caring for creation.")])
add_guide("Parenting", "parenting, parents, parent, children, child, kids, raising children, mothers, fathers", "Deuteronomy 6:4-9",
    "Israel is told to love God fully and to pass this faith on to their children in everyday life.",
    ["Verses 4-5 are known as the Shema.", "Teaching happens in ordinary moments, at home and on the road."],
    "Teach by example", "Find one everyday moment to share your faith or values with a child, and live what you teach.",
    ["What am I modeling for the children around me?", "When do conversations come up naturally?"],
    [("Ephesians 6:1-4", "Children are told to honor parents, and parents not to provoke their children."), ("Mark 10:13-16", "Jesus welcomes children.")])
add_guide("Friendship", "friend, friends, friendship, companionship", "Ecclesiastes 4:7-12",
    "The writer says two are better than one, because friends help, warm and defend each other.",
    ["The passage begins with a lonely person who works with no one to share the gain.", "The cord of three strands pictures strength in company."],
    "Invest in a friend", "Reach out to someone this week, either to encourage them or to ask for help.",
    ["Who has been a good friend to me?", "Who might need me to reach out?"],
    [("Proverbs 27:17", "Friends sharpen one another."), ("1 Samuel 18:1-4", "Jonathan’s loyal friendship with David.")])
add_guide("Church and fellowship", "church, fellowship, body of christ, community, congregation", "Acts 2:42-47",
    "The first believers devoted themselves to teaching, shared meals, prayer and caring for those in need.",
    ["This follows the coming of the Spirit at Pentecost earlier in Acts 2.", "They shared with anyone who had need."],
    "Belong and serve", "Consider how you can take part in a community of believers, by attending, serving or encouraging someone.",
    ["What do I gain from being part of a community?", "What could I contribute?"],
    [("1 Corinthians 12:12-27", "The church is pictured as one body with many parts."), ("Hebrews 10:23-25", "Believers are urged to meet and encourage one another.")])
add_guide("Spiritual gifts", "spiritual gifts, gifts, gifting, talents", "1 Corinthians 12:1-11",
    "Paul teaches that the Spirit gives different gifts to different people for the good of everyone.",
    ["Paul is correcting disorder in the church at Corinth.", "Christians differ on whether all the gifts listed continue today."],
    "Use what you’ve been given", "Ask trusted friends what strengths they see in you, then find a way to serve with them.",
    ["What am I good at that could help others?", "How can I serve without comparing myself?"],
    [("Romans 12:3-8", "Gifts are to be used with humility."), ("1 Peter 4:10-11", "Use your gift to serve others.")])
add_guide("Sharing your faith", "evangelism, witnessing, witness, sharing your faith, great commission, mission, missions, make disciples, discipleship", "Matthew 28:16-20",
    "Jesus sends his disciples to make disciples of all nations, and promises to be with them always.",
    ["Baptizing and teaching are part of the commission.", "The passage begins with Jesus’ authority and ends with his promise of presence."],
    "Share your story", "Think about how you could share your own story with one person, with kindness and respect.",
    ["Who could I encourage in their faith?", "What would I want to say in a few sentences?"],
    [("Acts 1:6-8", "The disciples are promised the Spirit’s power to be witnesses."), ("1 Peter 3:13-17", "Give an answer with gentleness and respect.")])

# ----- Core beliefs and practices -----
add_guide("The Lord’s Prayer", "lords prayer, our father, teach us to pray", "Luke 11:1-13",
    "The disciples ask Jesus to teach them to pray. He gives a short prayer, then encourages persistence and trust that God gives good gifts.",
    ["Matthew 6:9-13 gives a longer version of the prayer.", "The prayer moves from God’s name and kingdom to daily bread, forgiveness and protection.", "The story of the friend at midnight encourages bold persistence."],
    "Pray it slowly", "Pray the Lord’s Prayer slowly, pausing at each line to add your own words.",
    ["Which line do I find hardest to pray?", "What would I add in my own words?"],
    [("Matthew 6:9-13", "The version in the Sermon on the Mount."), ("Luke 18:1-8", "A persistent widow shows why to keep praying.")])
add_guide("The Ten Commandments", "ten commandments, 10 commandments, commandments, the law, law, obedience, obey", "Exodus 20:1-17",
    "God gives Israel ten commands that begin with who God is and set out how to love God and others.",
    ["The commandments open by reminding Israel that God rescued them from Egypt.", "The first set concern God and the later ones concern relationships with people.", "Traditions number the commandments differently."],
    "Love God and others", "Read the commands slowly, then ask which one you most need to take seriously.",
    ["Which commandment do I overlook most?", "How do these point to loving God and people?"],
    [("Matthew 22:34-40", "Jesus sums up the law as loving God and neighbor."), ("Romans 13:8-10", "Love fulfills the law.")])
add_guide("Creation", "creation, creator, genesis, beginning, origins, in the beginning, nature, creation story", "Genesis 1:1-31",
    "The chapter presents God as the creator of everything, who calls creation good and makes people in his image.",
    ["The refrain ‘and God saw that it was good’ repeats through the chapter.", "Christians differ on how to read Genesis 1, such as literal days, long ages or a literary framework."],
    "Notice the Creator", "Spend time outside or look at something in nature, and thank God for it.",
    ["What does this chapter say about God?", "What does it say about people?"],
    [("Psalms 19:1-6", "The heavens declare God’s glory."), ("Colossians 1:15-17", "All things were made through Christ.")])
add_guide("Baptism", "baptism, baptize, baptized, baptizing, baptise, baptised", "Romans 6:1-14",
    "Paul describes baptism as sharing in Christ’s death and resurrection, so that believers live a new life.",
    ["Paul is answering whether grace gives permission to sin.", "Verse 4 speaks of being buried with Christ and raised to walk in new life.", "Churches differ on how and when baptism is practised."],
    "Live the new life", "Remember what baptism points to, and choose one way to live out your new life in Christ.",
    ["What does baptism mean to me?", "What does new life look like day to day?"],
    [("Matthew 28:16-20", "Jesus tells his disciples to baptize and teach."), ("Acts 2:37-41", "Many are baptized after Peter’s sermon at Pentecost.")])
add_guide("The Lord’s Supper", "communion, lords supper, eucharist, last supper, holy communion", "Luke 22:14-23",
    "At his last meal before his death, Jesus gives the bread and cup new meaning, pointing to his body and a new covenant.",
    ["The meal took place at Passover.", "Churches differ in how they understand and practise it, and what they call it."],
    "Remember Jesus", "Take a few minutes to reflect on what Jesus gave, and give thanks.",
    ["What does remembering Jesus mean to me?", "Is there anyone I need to be reconciled with first?"],
    [("1 Corinthians 11:23-29", "Paul passes on the tradition and urges care in how it is shared."), ("John 6:47-58", "Jesus calls himself the bread of life, which traditions read differently.")])
add_guide("The cross", "cross, crucifixion, good friday, death of jesus, atonement", "Mark 15:21-39",
    "Mark describes how Jesus is crucified and dies, and how a Roman centurion declares him the Son of God.",
    ["Mark records darkness over the land and the tearing of the temple curtain.", "Churches describe the meaning of the cross in different ways."],
    "Remember the cost", "Read the account slowly, and thank God for what Jesus went through.",
    ["What stands out about how Jesus faced suffering?", "What does the cross say about God’s love?"],
    [("Isaiah 53:3-6", "A prophecy of a suffering servant who bears others’ sins."), ("1 Peter 2:21-25", "Christ’s suffering is described as an example and a healing.")])
add_guide("The resurrection", "resurrection, easter, risen, empty tomb, he is risen, jesus rose", "Luke 24:1-12",
    "Women find the tomb empty and are told that Jesus has risen. They report it to the disciples, who struggle to believe.",
    ["The women are the first witnesses.", "The angels remind them what Jesus had told them earlier."],
    "Live in hope", "Reflect on what the resurrection means for your hopes and fears.",
    ["What would change if Jesus did rise?", "Where do I need resurrection hope?"],
    [("1 Corinthians 15:1-11", "Paul lists witnesses of the risen Christ."), ("1 Peter 1:3-9", "The resurrection gives a living hope.")])
add_guide("Christmas", "christmas, birth of jesus, nativity, advent, incarnation, bethlehem", "Luke 2:1-20",
    "Jesus is born in Bethlehem, angels announce good news to shepherds, and the shepherds go to see him.",
    ["Luke places the birth in history, naming Caesar Augustus and Quirinius.", "The first announcement goes to shepherds, ordinary working people."],
    "Welcome the good news", "Slow down this season to read the story, and thank God for sending Jesus.",
    ["What does it mean that God came as a child?", "Who could I share this story with?"],
    [("Matthew 1:18-25", "Joseph’s account of the birth."), ("John 1:1-14", "The Word became flesh and lived among us.")])
add_guide("Heaven and eternal life", "heaven, eternal life, afterlife, death, dying, life after death, new heaven, new earth", "Revelation 21:1-7",
    "John sees a new heaven and earth where God lives with his people and wipes away every tear.",
    ["Revelation uses symbolic imagery.", "The focus is on God living with people, and Christians differ on details of the afterlife."],
    "Hold on to the promise", "Let this promise comfort you, especially if you are grieving, and consider who might need it too.",
    ["What comfort does this passage give?", "Who needs this hope?"],
    [("John 14:1-7", "Jesus promises a place for his followers."), ("1 Corinthians 15:50-58", "The perishable will be raised imperishable.")])


CHAPTERS = dict(BOOKS)
OT_COUNT = 39
# 37-day plan: Mark, then John
PLAN = [("Mark", c) for c in range(1, 17)] + [("John", c) for c in range(1, 22)]
# Public-domain translations available from bible-api.com
VERSIONS = {"web": "World English Bible", "kjv": "King James Version",
            "asv": "American Standard Version", "bbe": "Bible in Basic English",
            "darby": "Darby Bible"}
ALIASES = {"ps": "psalms", "psalm": "psalms", "jn": "john", "song of songs": "song of solomon"}
REF = re.compile(r"^((?:[1-3]\s*)?[A-Za-z][A-Za-z ]*?)\s*([0-9]+)"
                 r"(?:\s*:\s*([0-9]+)(?:\s*[-–]\s*([0-9]+))?)?$")


def parse_ref(text):
    m = REF.match(text.strip())
    if not m:
        return None
    name = re.sub(r"\s+", " ", m[1].strip().lower())
    name = re.sub(r"^(\d)(?=[a-z])", r"\1 ", name)
    target = ALIASES.get(name, name)
    found = [b for b, _ in BOOKS if b.lower() == target] or \
            [b for b, _ in BOOKS if b.lower().startswith(target)]
    if len(found) != 1:
        return None
    book, chapter = found[0], int(m[2])
    verse = int(m[3]) if m[3] else None
    end = int(m[4]) if m[4] else None
    if not 1 <= chapter <= CHAPTERS[book] or verse == 0 or (end is not None and end < verse):
        return None
    reference = f"{book} {chapter}" + (f":{verse}" if verse else "") + (f"-{end}" if end else "")
    return {"book": book, "chapter": chapter, "verse": verse, "reference": reference}


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"[’']", "", text.lower()))


def find_guide(query, ref):
    key = _plain(ref["reference"] if ref else query)
    return next((g for g in GUIDES if key == _plain(g["title"]) or key in g["aliases"]
                 or key == g["passage"].lower()), None)


# Book codes used by the section-title service, in the same order as BOOKS
CODES = ("GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO "
         "ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL MAT "
         "MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE "
         "2PE 1JN 2JN 3JN JUD REV").split()


async def fetch_titles(book, chapter):
    """Section titles from the Berean Standard Bible, as {first verse number: title}."""
    url = f"https://bible.helloao.org/api/BSB/{CODES[book]}/{chapter}.json"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(url)
        r.raise_for_status()
        titles, waiting = {}, []
        for item in r.json()["chapter"]["content"]:
            if item["type"] == "heading":
                waiting.append(" ".join(p for p in item["content"] if isinstance(p, str)))
            elif item["type"] == "verse" and waiting:
                titles[item["number"]] = " — ".join(waiting)
                waiting = []
        return titles
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {}  # titles are optional; the chapter still shows without them


async def fetch_verses(reference, version):
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(f"https://bible-api.com/{reference}", params={"translation": version})
        if r.status_code == 404:
            raise RuntimeError("Passage not found. Check the chapter and verse numbers.")
        if r.status_code == 429:
            raise RuntimeError("The Bible text service is busy. Try again in a moment.")
        r.raise_for_status()
        verses = r.json()["verses"]
        if not verses or not all(isinstance(v["verse"], int) and isinstance(v["text"], str) for v in verses):
            raise ValueError
        # Some translations contain hard line breaks; let the screen do the wrapping
        for v in verses:
            v["text"] = " ".join(v["text"].split())
        return verses
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise RuntimeError("Couldn’t get the Bible text. Check your connection and try again.")


# ---------- Screens ----------
BG, SURFACE, LINE = "#141B2D", "#1E2740", "#2C3756"
INK, MUTED, GOLD = "#ECE8DC", "#8E97AD", "#C9A24B"
HIGHLIGHTS = {"gold": GOLD, "sage": "#7FA88A", "rose": "#C4788A", "sky": "#6EA3D4"}


def text(value, size=16, color=INK, **kw):
    return ft.Text(value, size=size, color=color, **kw)


def title(value):
    return text(value, 26, font_family="Georgia", weight=ft.FontWeight.W_600)


def heading(value):
    return text(value, color=GOLD, weight=ft.FontWeight.W_600)


def card(controls, on_click=None, color=None):
    return ft.Container(ft.Column(controls, spacing=6), bgcolor=SURFACE, border_radius=10,
                        padding=14, on_click=on_click,
                        border=ft.Border(left=ft.BorderSide(4, color)) if color else None)


def button(label, on_click):
    return ft.FilledButton(label, on_click=on_click, bgcolor=GOLD, color=BG)


def chip(label, on, on_click):
    return ft.Container(text(label, 13, BG if on else MUTED), on_click=on_click,
                        bgcolor=GOLD if on else None, border=ft.Border.all(1, GOLD if on else LINE),
                        border_radius=16, padding=ft.Padding(12, 6, 12, 6))


def scroller(controls=None):
    return ft.ListView(controls or [], expand=True, spacing=12, padding=20)


async def main(page: ft.Page):
    page.title, page.bgcolor, page.padding = "Bible Study", BG, 0
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = ft.Theme(color_scheme_seed=GOLD)
    prefs = ft.SharedPreferences()

    async def load(key, default):
        try:
            raw = await prefs.get(key)
            return json.loads(raw) if raw else default
        except Exception:
            return default

    def save(key):
        page.run_task(prefs.set, key, json.dumps(state[key]))

    state = {"loc": await load("loc", {"book": 42, "chapter": 1}),
             "marks": await load("marks", {}),
             "planDone": await load("planDone", []),
             "version": await load("version", "web")}

    # ---------- Reader ----------
    reader_head = ft.Column(spacing=8)
    reader_body = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=14)
    current = {"request": 0, "verses": [], "titles": {}, "focus": None}

    def key_for(number):
        name = BOOKS[state["loc"]["book"]][0]
        return f"{name}|{state['loc']['chapter']}|{state['version']}|{number}"

    def draw_verses():
        rows = []
        for v in current["verses"]:
            n = v["verse"]
            mark = state["marks"].get(key_for(n), {})
            color = mark.get("color")
            body = [text(v["text"].strip(), 19, font_family="Georgia")]
            if color:
                body[0].bgcolor = ft.Colors.with_opacity(0.33, HIGHLIGHTS[color])
            if mark.get("note"):
                body.append(text(mark["note"], 14, MUTED, italic=True))
            if n in current["titles"]:
                rows.append(ft.Container(text(current["titles"][n], 18, GOLD, font_family="Georgia",
                                              weight=ft.FontWeight.W_600),
                                         padding=ft.Padding(36, 8, 0, 0)))
            rows.append(ft.Container(
                ft.Row([text(str(n), 12, GOLD, width=26), ft.Column(body, expand=True)],
                       vertical_alignment=ft.CrossAxisAlignment.START),
                key=ft.ScrollKey(n), bgcolor=SURFACE if n == current["focus"] else None,
                border_radius=8, on_click=lambda e, n=n: edit_verse(n)))
        reader_body.controls = rows

    async def load_chapter(focus=None):
        current["request"] += 1
        request = current["request"]
        name, chapter = BOOKS[state["loc"]["book"]][0], state["loc"]["chapter"]
        reader_head.controls = [
            ft.Container(ft.Column([title(f"{name} {chapter}"),
                text(f"{VERSIONS[state['version']]} · tap to choose a book or chapter", 13, MUTED)]),
                on_click=lambda e: pick_book()),
            ft.Row([chip(v.upper(), v == state["version"], lambda e, v=v: set_version(v))
                    for v in VERSIONS], wrap=True)]
        reader_body.controls = [ft.ProgressRing(color=GOLD)]
        page.update()
        try:
            verses, titles = await asyncio.gather(
                fetch_verses(f"{name} {chapter}", state["version"]),
                fetch_titles(state["loc"]["book"], chapter))
        except RuntimeError as error:
            if request == current["request"]:
                reader_body.controls = [text(str(error)),
                                        button("Retry", lambda e: page.run_task(load_chapter, focus))]
                page.update()
            return
        if request != current["request"]:  # a newer chapter was chosen meanwhile
            return
        current.update(verses=verses, titles=titles, focus=focus)
        draw_verses()
        page.update()
        await asyncio.sleep(0.1)
        if focus:
            await reader_body.scroll_to(scroll_key=focus, duration=0)
        else:
            await reader_body.scroll_to(offset=0, duration=0)

    def go(book, chapter, focus=None):
        state["loc"] = {"book": book, "chapter": chapter}
        save("loc")
        page.run_task(load_chapter, focus)

    def set_version(version):
        state["version"] = version
        save("version")
        page.run_task(load_chapter)

    def step(delta):
        book, chapter = state["loc"]["book"], state["loc"]["chapter"] + delta
        if 1 <= chapter <= BOOKS[book][1]:
            go(book, chapter)
        elif chapter < 1 and book > 0:
            go(book - 1, BOOKS[book - 1][1])
        elif chapter > BOOKS[book][1] and book < len(BOOKS) - 1:
            go(book + 1, 1)

    def pick_book():
        items = scroller()
        sheet = ft.BottomSheet(ft.Container(items, height=600), bgcolor=BG, scrollable=True)

        def choose(book, chapter):
            page.pop_dialog()
            go(book, chapter)

        def show_books():
            items.controls = [title("Choose a book")] + [
                ft.ListTile(title=name, subtitle=f"{'Old' if i < OT_COUNT else 'New'} Testament · {count} ch.",
                            on_click=lambda e, i=i: show_chapters(i))
                for i, (name, count) in enumerate(BOOKS)]

        def show_chapters(book):
            items.controls = [title(f"{BOOKS[book][0]} chapters"),
                              ft.TextButton("Back to books", on_click=lambda e: (show_books(), items.update()))] + [
                ft.ListTile(title=f"Chapter {c}", on_click=lambda e, c=c: choose(book, c))
                for c in range(1, BOOKS[book][1] + 1)]
            items.update()

        show_books()
        page.show_dialog(sheet)

    def edit_verse(number):
        key = key_for(number)
        note = ft.TextField(value=state["marks"].get(key, {}).get("note", ""), multiline=True,
                            min_lines=3, hint_text="Write a note on this verse")
        swatches = ft.Row(spacing=14)

        def save_mark(field, value):
            mark = dict(state["marks"].get(key, {}))
            mark[field] = value
            mark["text"] = next((v["text"].strip() for v in current["verses"] if v["verse"] == number), "")
            if mark.get("color") or mark.get("note"):
                state["marks"][key] = mark
            else:
                state["marks"].pop(key, None)
            save("marks")
            draw_verses()
            draw_swatches()
            page.update()

        def draw_swatches():
            chosen = state["marks"].get(key, {}).get("color")
            swatches.controls = [ft.Container(
                width=40, height=40, border_radius=20, bgcolor=hex_, tooltip=f"Highlight {name}",
                border=ft.Border.all(3, INK) if name == chosen else None,
                on_click=lambda e, name=name: save_mark("color", None if name == state["marks"].get(key, {}).get("color") else name))
                for name, hex_ in HIGHLIGHTS.items()]

        def save_note(e):
            save_mark("note", note.value.strip() or None)
            page.pop_dialog()

        draw_swatches()
        name, chapter = key.split("|")[:2]
        page.show_dialog(ft.BottomSheet(ft.Container(ft.Column(
            [title(f"{name} {chapter}:{number}"), swatches, note,
             ft.Row([button("Save note", save_note),
                     ft.OutlinedButton("Done", on_click=lambda e: page.pop_dialog())])],
            tight=True, spacing=14), padding=20), bgcolor=SURFACE, scrollable=True))

    reader = ft.Column([
        ft.Container(reader_head, padding=ft.Padding(20, 20, 20, 0)),
        ft.Container(reader_body, expand=True, padding=ft.Padding(20, 0, 20, 0)),
        ft.Container(ft.Row([ft.OutlinedButton("Previous", expand=True, on_click=lambda e: step(-1)),
                             ft.OutlinedButton("Next", expand=True, on_click=lambda e: step(1))]),
                     padding=ft.Padding(20, 0, 20, 8))], expand=True)

    def open_ref(book_name, chapter, verse=None):
        nav.selected_index = 0
        body.content = reader
        go(next(i for i, b in enumerate(BOOKS) if b[0] == book_name), chapter, verse)

    def open_text(reference):
        r = parse_ref(reference)
        if r:
            open_ref(r["book"], r["chapter"], r["verse"])

    # ---------- Study ----------
    study = {"picked": ["kjv", "web", "bbe"], "result": None, "passages": [], "ref": None,
             "error": "", "loading": False, "deeper": False, "by_verse": False}
    query = ft.TextField(label="Topic or passage", hint_text="forgiveness, or Romans 8:1-11",
                         on_submit=lambda e: page.run_task(run_study))
    version_chips = ft.Row(wrap=True)
    results = scroller()

    def toggle_version(v):
        picked = study["picked"]
        if v not in picked:
            picked.append(v)
        elif len(picked) > 1:
            picked.remove(v)
        draw_study()

    def flip(key):
        study[key] = not study[key]
        draw_study()

    def all_topics():
        if not study["loading"]:
            study.update(result=None, passages=[], error="", ref=None)
            query.value = ""
            draw_study()

    def study_topic(topic):
        if not study["loading"]:
            query.value = topic
            page.run_task(run_study)

    async def run_study(e=None):
        q = (query.value or "").strip()
        if not q or study["loading"]:
            return
        ref = parse_ref(q)
        guide = find_guide(q, ref)
        looks_like_ref = re.search(r"\d+\s*[:–-]|^.*[A-Za-z]\s*\d+$", q)
        study.update(result=None, passages=[], error="", ref=None)
        if not ref and not guide and looks_like_ref:
            study["error"] = "Check the reference and try a format like John 3:16-21."
            return draw_study()
        passage = ref["reference"] if ref else guide["passage"] if guide else None
        study.update(loading=True, ref=passage, result=guide)
        draw_study()
        try:
            if passage:
                picked = list(study["picked"])
                replies = await asyncio.gather(*(fetch_verses(passage, v) for v in picked),
                                               return_exceptions=True)
                study["passages"] = [{"version": v, "name": VERSIONS[v], "verses": r}
                                     for v, r in zip(picked, replies) if not isinstance(r, Exception)]
                failed = [(v, r) for v, r in zip(picked, replies) if isinstance(r, Exception)]
                if failed:
                    study["error"] = ", ".join(v.upper() for v, _ in failed) + f" · {failed[0][1]}"
            elif not guide:
                study["error"] = "Try a guided topic below, or enter a passage to compare translations."
        except RuntimeError as error:
            study["error"] = str(error)
        finally:
            study["loading"] = False
            draw_study()

    def draw_study():
        version_chips.controls = [chip(v.upper(), v in study["picked"], lambda e, v=v: toggle_version(v))
                                  for v in VERSIONS]
        result, passages, out = study["result"], study["passages"], []

        def bullets(items):
            out.extend(text("• " + i) for i in items)

        if not result and not passages:
            out.append(heading("Guided topics"))
            out += [card([heading(g["title"]), text(g["passage"], 13, MUTED)],
                         lambda e, t=g["title"]: study_topic(t)) for g in GUIDES]
        if study["loading"]:
            out.append(ft.ProgressRing(color=GOLD))
        if study["error"]:
            out.append(text(study["error"]))
        if result:
            out.append(ft.TextButton("← All topics", on_click=lambda e: all_topics()))
            out += [title(result["title"]), text("Guided study", 13, MUTED)]
            out.append(ft.TextButton(f"Read {result['passage']}", on_click=lambda e: open_text(result["passage"])))
            out += [ft.Row([chip("Quick guide", not study["deeper"], lambda e: (study.update(deeper=False), draw_study())),
                            chip("Go deeper", study["deeper"], lambda e: (study.update(deeper=True), draw_study()))]),
                    heading("What it means, in simple words"), text(result["meaning"], 19)]
            if study["deeper"]:
                out.append(heading("Study notes"))
                bullets(result["notes"])
            out += [heading(f"Lesson: {result['lesson']['title']}"), text(result["lesson"]["body"], 19)]
            bullets(result["lesson"]["apply"])
            out.append(heading("Related scriptures"))
            out += [card([heading(r["ref"]), text(r["why"])], lambda e, ref=r["ref"]: open_text(ref))
                    for r in result["related"]]
        if passages:
            out += [heading("The passage in each version"),
                    ft.TextButton(f"Read {study['ref']} in context", on_click=lambda e: open_text(study["ref"]))]
            if len(passages) > 1:
                out.append(ft.TextButton("Group by translation" if study["by_verse"] else "Compare verse by verse",
                                         on_click=lambda e: flip("by_verse")))
            if study["by_verse"] and len(passages) > 1:
                for n in sorted({v["verse"] for p in passages for v in p["verses"]}):
                    rows = [heading(f"Verse {n}")]
                    for p in passages:
                        found = next((v["text"].strip() for v in p["verses"] if v["verse"] == n), "Verse unavailable")
                        rows += [text(p["name"], 13, MUTED), text(found, 19)]
                    out.append(card(rows))
            else:
                out += [card([heading(p["name"]), text(" ".join(v["text"].strip() for v in p["verses"]), 19)])
                        for p in passages]
            if not study["loading"]:
                out.append(heading("Questions for comparing translations"))
                bullets(["Which words differ? Do the differences change the main idea?",
                         "What do the verses before and after this passage add?"])
        results.controls = out
        page.update()

    study_view = ft.Column([ft.Container(ft.Column([
        title("Study"), query, text("Versions to compare (for passages)", 13, MUTED), version_chips,
        button("Study this", run_study)]), padding=20), results], expand=True)

    # ---------- Saved ----------
    def saved_view():
        items = []
        for key, mark in state["marks"].items():
            book, chapter, _version, verse = key.split("|")
            rows = [heading(f"{book} {chapter}:{verse}"), text(mark.get("text", ""), 19)]
            if mark.get("note"):
                rows.append(text(mark["note"], 14, MUTED, italic=True))
            items.append(card(rows, lambda e, b=book, c=int(chapter), v=int(verse): open_ref(b, c, v),
                              HIGHLIGHTS.get(mark.get("color"))))
        empty = text("Nothing saved yet. Tap any verse in the Read tab to highlight it or add a note.")
        return scroller([title("Saved verses")] + (items or [empty]))

    # ---------- Plan ----------
    def plan_view():
        done = state["planDone"]
        summary = text(f"{len(done)} of {len(PLAN)} days complete", 13, MUTED)

        def toggle(e, i):
            if e.control.value and i not in done:
                done.append(i)
            elif not e.control.value and i in done:
                done.remove(i)
            summary.value = f"{len(done)} of {len(PLAN)} days complete"
            save("planDone")
            page.update()

        rows = [ft.Row([ft.Checkbox(value=i in done, on_change=lambda e, i=i: toggle(e, i)),
                        ft.TextButton(f"Day {i + 1}: {book} {chapter}",
                                      on_click=lambda e, b=book, c=chapter: open_ref(b, c))])
                for i, (book, chapter) in enumerate(PLAN)]
        return scroller([title("Mark and John"), summary] + rows)

    # ---------- Tabs ----------
    def change_tab(e):
        body.content = [lambda: reader, lambda: study_view, saved_view, plan_view][nav.selected_index]()
        page.update()

    body = ft.Container(reader, expand=True)
    nav = ft.NavigationBar(on_change=change_tab, bgcolor=SURFACE, destinations=[
        ft.NavigationBarDestination(icon=icon, label=label) for icon, label in
        [(ft.Icons.MENU_BOOK, "Read"), (ft.Icons.SEARCH, "Study"),
         (ft.Icons.BOOKMARK, "Saved"), (ft.Icons.CHECKLIST, "Plan")]])
    page.navigation_bar = nav
    page.add(ft.SafeArea(body, expand=True))
    draw_study()
    await load_chapter()


if __name__ == "__main__":
    ft.run(main)
