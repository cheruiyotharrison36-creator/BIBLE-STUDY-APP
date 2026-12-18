"""Streamlit Bible study app for desktop and mobile browsers.

Install:  pip install -r requirements.txt
Run:      streamlit run bible_app_streamlit.py
"""
import json
import re

import httpx
httpx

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


# ----- Everyday life and relationships -----
add_guide("Dating and relationships", "dating, boyfriend, girlfriend, relationship, relationships, singleness, single, engagement",
    "1 Corinthians 13:4-7",
    "Healthy relationships are marked by patient, truthful love rather than selfishness or control.",
    ["Love describes conduct, not merely a feeling.", "Dating should include wisdom, boundaries and concern for each other's well-being."],
    "Choose healthy love", "Look for a relationship that encourages faithfulness, honesty and mutual respect.",
    ["What boundaries would protect both of us?", "Do we bring out the best in one another?"],
    [("2 Corinthians 6:14", "Paul encourages believers to consider spiritual unity."), ("Philippians 2:3-4", "Look to the interests of others, not only yourself.")])
add_guide("Conflict and reconciliation", "conflict, reconciliation, reconcile, disagreement, arguments, fight, offense, offended",
    "Matthew 5:23-24",
    "Jesus teaches that worship is connected with repairing relationships and seeking peace.",
    ["Address the harm rather than hiding behind appearances.", "Reconciliation may require accountability and, in abusive situations, safe support."],
    "Pursue peace wisely", "Take an honest first step toward repair while protecting people from harm.",
    ["What happened, and what part am I responsible for?", "What next step is safe and reasonable?"],
    [("Romans 12:18", "Live at peace with others as far as it depends on you."), ("Colossians 3:13", "Forgive as the Lord has forgiven you.")])
add_guide("Boundaries", "boundaries, boundary, saying no, limits, consent, people pleasing",
    "Galatians 6:2-5",
    "Scripture calls believers to carry one another's burdens while also taking responsibility for their own lives.",
    ["Healthy community includes both support and personal responsibility.", "A boundary makes a request or limit clear; it does not control another person."],
    "Set a loving limit", "Name a limit clearly and kindly, and choose a response you can sustain.",
    ["What am I responsible for?", "What is outside my responsibility?"],
    [("Matthew 10:14", "Jesus gives disciples freedom to move on in some situations."), ("Ephesians 4:15", "Speak truth in love.")])
add_guide("Family", "family, relatives, parents, children, siblings, inlaws, extended family",
    "Joshua 24:15",
    "Joshua calls families to make a deliberate decision about whom they will serve.",
    ["Faith can shape family identity and daily choices.", "Family disagreements require patience, wisdom and respect."],
    "Love your household", "Choose one practical act of care or faith for someone in your family.",
    ["How can I serve my family?", "What conversation needs patience?"],
    [("Deuteronomy 6:4-9", "Teach faith in ordinary family life."), ("Colossians 3:18-21", "Relationships in a household should be marked by mutual care.")])
add_guide("Marriage communication", "marriage communication, communication, listening, conversation, communication in marriage",
    "James 1:19",
    "Listening carefully and speaking slowly can help couples understand and respond rather than react.",
    ["This principle applies during ordinary and difficult conversations.", "Seek professional help if conflict becomes unsafe or controlling."],
    "Listen before replying", "Choose a calm time and repeat back what you heard before giving your response.",
    ["What am I trying to understand?", "How can I speak so the other person feels heard?"],
    [("Proverbs 15:1", "A gentle answer turns away anger."), ("Ephesians 4:29", "Let speech build others up.")])
add_guide("Care for the elderly", "elderly, aging, old age, senior, grandparents, caregivers",
    "Leviticus 19:32",
    "People are instructed to honor and respect older adults.",
    ["Care is both practical and relational.", "Serving an elderly person may also involve respecting their wishes and dignity."],
    "Honor and help", "Ask an older person what kind of help or attention would be meaningful.",
    ["Who needs practical support?", "How can I listen and show respect?"],
    [("1 Timothy 5:8", "Families are called to care for their own."), ("Psalm 71:18", "Ask God to help people continue to testify of his faithfulness.")])
add_guide("Singleness", "singleness, single, unmarried, celibacy",
    "1 Corinthians 7:32-35",
    "Paul describes singleness as an opportunity to devote attention to the Lord while acknowledging real human needs.",
    ["The Bible neither treats marriage as a prerequisite for faith nor as an achievement every person must pursue.", "Paul's advice depends on different circumstances and gifts."],
    "Live faithfully and fully", "Use this season for growth, service and meaningful relationships.",
    ["What is good about this season?", "Where might God be calling me to serve?"],
    [("Isaiah 56:3-5", "God gives belonging beyond the old family structures."), ("Matthew 19:10-12", "Jesus discusses singleness with care and nuance.")])
add_guide("Divorce and separation", "divorce, separated, separation, remarriage, broken marriage",
    "Malachi 2:13-16",
    "Scripture treats marriage covenant seriously and takes the pain of broken relationships seriously too.",
    ["Believers differ on applications of divorce teaching.", "Safety is essential if abuse or danger is present."],
    "Seek truth and safety", "Talk with wise, trusted counselors and prioritize the safety of everyone involved.",
    ["What is the full context?", "Who can offer wise, safe counsel?"],
    [("Matthew 19:3-9", "Jesus discusses marriage, covenant and divorce."), ("Psalm 34:18", "God is near the brokenhearted.")])

# ----- Health and difficult emotions -----
add_guide("Fear", "fear, afraid, fright, scared, terror",
    "Isaiah 41:10",
    "God calls his people to courage because he promises his presence and strength.",
    ["Fear can be a signal that needs wisdom and support.", "God's presence does not mean denying danger or a health concern."],
    "Trust in small steps", "Name the fear, seek wise help and take the next safe step.",
    ["What am I afraid of?", "What evidence points to hope?"],
    [("Psalm 56:3-4", "Trust God even while afraid."), ("2 Timothy 1:7", "God gives power, love and self-control.")])
add_guide("Anxiety", "panic, panic attack, anxious, anxiety, stress, overwhelmed",
    "Philippians 4:6-7",
    "Paul invites people to replace worry with prayer, thanksgiving and trust.",
    ["Prayer and emotional support can work together.", "Seek urgent help if anxiety is causing you to consider harming yourself or others."],
    "Bring worries to God", "Write down the concern, pray, breathe slowly and seek support if needed.",
    ["What is in my control?", "Who can help carry this with me?"],
    [("Psalm 94:18-19", "God's care brings comfort to a worried mind."), ("Matthew 11:28-30", "Jesus invites the burdened to come to him.")])
add_guide("Grief", "grief, grieving, mourning, loss, bereavement, death",
    "John 11:32-36",
    "Jesus meets mourning people with compassion and even weeps beside them.",
    ["Grief is not a failure of faith.", "The pace and shape of grief vary widely."],
    "Mourn honestly", "Allow grief to be present, remember the loved one and seek a safe community.",
    ["What do I miss most?", "Who can sit with me without rushing me?"],
    [("Psalm 23", "God is near in the valley."), ("Revelation 21:4", "God will wipe away every tear.")])
add_guide("Trauma", "trauma, traumatic, flashback, ptsd, abuse, survivor",
    "Psalm 147:3",
    "God heals the brokenhearted and binds wounds.",
    ["Trauma is a response to overwhelming harm, not a personal weakness.", "Professional trauma-informed care may be important."],
    "Protect and heal", "Create safety, reduce pressure and get help from someone equipped to support recovery.",
    ["What makes me feel safe?", "Who is trustworthy and safe to involve?"],
    [("Psalm 34:18", "God is near the brokenhearted."), ("Isaiah 61:1-3", "God brings comfort and restoration.")])
add_guide("Body and health", "health, body, illness, sick, sickness, disease, healing",
    "Psalm 103:1-5",
    "The psalm thanks God for forgiveness and restoration while acknowledging human frailty.",
    ["Faith, treatment and wise care are not enemies.", "Prayer does not replace medical attention or emergency care."],
    "Care for body and soul", "Pray, accept support and take medically appropriate steps.",
    ["What care do I need?", "Who can help me access it?"],
    [("James 5:14-16", "The community is encouraged to pray and support those who are ill."), ("Luke 10:34", "A Samaritan uses practical care for an injured person.")])
add_guide("Sleep", "sleep, insomnia, restlessness, sleep problems",
    "Psalm 4:8",
    "The psalmist rests in safety because he trusts God.",
    ["Regular routines and appropriate help can support sleep.", "Persistent sleep problems can have medical causes."],
    "Prepare for rest", "Create a simple, calm evening routine and seek care if sleep problems continue.",
    ["What is disrupting rest?", "What simple habit can support it?"],
    [("Matthew 11:28", "Jesus invites the weary to come to him."), ("Psalm 127:2", "God cares for his people even while they sleep.")])
add_guide("Overthinking", "overthinking, rumination, indecision, decisions, worry loop",
    "Matthew 6:34",
    "Jesus encourages attention to today's needs rather than letting tomorrow's worries control us.",
    ["This is not a call to ignore planning.", "A trusted voice can help move rumination into action."],
    "Bring the thought to a point", "Write the concern, decide what needs action today and set the rest aside.",
    ["What can I do today?", "What do I need to stop trying to control?"],
    [("Isaiah 26:3", "God gives peace to a mind stayed on him."), ("Proverbs 16:9", "People plan, but God directs.")])

# ----- Character, work and stewardship -----
add_guide("Self-control", "self control, self-control, discipline, restraint, impulse",
    "Proverbs 25:28",
    "A person who lacks restraint is compared with a city with broken defenses.",
    ["Self-control grows through habits, support and wise limits.", "Repeated struggles may need practical or professional support."],
    "Build a wise defense", "Choose one clear boundary and a person or practice that helps you keep it.",
    ["What situation reduces my control?", "What structure would help?"],
    [("Galatians 5:22-23", "Self-control is part of the fruit of the Spirit."), ("1 Corinthians 9:24-27", "Train for lasting goals.")])
add_guide("Procrastination", "procrastination, lazy, laziness, delay, discipline",
    "Proverbs 6:6-11",
    "Wisdom uses the example of an ant to encourage steady preparation and work.",
    ["Sometimes delay comes from fear or overwhelm, not laziness.", "Small starts can create momentum."],
    "Take the next small step", "Name one action that takes ten minutes and begin.",
    ["What am I avoiding?", "What would a small first step look like?"],
    [("Ecclesiastes 9:10", "Put effort into whatever your hands find to do."), ("Colossians 3:23", "Work wholeheartedly as for the Lord.")])
add_guide("Success and achievement", "success, achievement, ambition, goals, ambition goals",
    "Psalm 127:1",
    "Effort is important, but lasting success depends on recognizing God's place in the work.",
    ["Success in Scripture is not merely status or wealth.", "Ambition can be healthy when governed by love and integrity."],
    "Build with purpose", "Choose goals that serve God, others and faithful responsibility.",
    ["Why do I want this success?", "Who or what might I harm to achieve it?"],
    [("Matthew 6:33", "Seek God's kingdom before other priorities."), ("Proverbs 16:3", "Commit plans to the Lord.")])
add_guide("Failure", "failure, failing, setback, mistake, lost, starting over",
    "Micah 7:8",
    "Even after falling, God's people are encouraged to rise again.",
    ["Failure can reveal limits and need for help.", "Review it honestly without making it your identity."],
    "Learn and begin again", "Name what was learned, repair what you can and take the next faithful step.",
    ["What can I learn?", "What step is possible now?"],
    [("Proverbs 24:16", "The righteous rise again after falling."), ("Lamentations 3:22-23", "God's mercies are renewed.")])
add_guide("Money and debt", "debt, budget, finances, financial stress, bills, borrowing",
    "Proverbs 22:7",
    "Debt creates pressure and Scripture encourages responsible, truthful stewardship.",
    ["Money stress deserves a practical plan and trusted support.", "No one should be shamed for seeking help."],
    "Make a practical plan", "List obligations, seek advice and choose a sustainable next step.",
    ["What is owed and what is coming in?", "Who can help me make a realistic plan?"],
    [("Matthew 6:19-21", "Do not let possessions become the center of life."), ("Luke 14:28", "Count the cost before committing.")])
add_guide("Generosity", "generosity, generosity and giving, charitable, charity, sharing",
    "Acts 20:35",
    "The early church remembered Jesus' teaching that giving brings blessing.",
    ["Generosity includes resources, time and attention.", "Healthy giving leaves room for wise and responsible care."],
    "Give wisely", "Choose a specific, sustainable way to serve someone or a cause.",
    ["Who has a real need?", "What can I give without neglecting responsibility?"],
    [("2 Corinthians 9:7", "Give willingly and cheerfully."), ("Luke 6:38", "Give with a generous spirit.")])
add_guide("Environment and creation care", "environment, creation care, nature care, ecology, stewardship of creation",
    "Genesis 2:15",
    "Humanity is given responsibility to care for creation.",
    ["Care for creation is a stewardship question, not only a debate.", "Small practical choices can be combined with support for fair policies."],
    "Care for creation", "Choose one responsible action that protects people and the natural world.",
    ["What needs care in my community?", "What change is realistic and lasting?"],
    [("Psalm 24:1", "The earth belongs to the Lord."), ("Psalm 104:24", "Creation reflects God's wisdom.")])
add_guide("Technology and screen use", "technology, phone, screen time, social media, internet, digital life",
    "Psalm 101:3",
    "The psalm expresses the choice to avoid destructive influences.",
    ["Technology is a tool whose effects depend on how it is used.", "Set boundaries where digital habits harm attention or relationships."],
    "Use technology wisely", "Choose limits that protect sleep, relationships and attention.",
    ["How does technology affect me?", "What boundary would help?"],
    [("Colossians 3:17", "Let the Lord shape words and actions."), ("Ecclesiastes 4:9-10", "Human connection matters.")])
add_guide("Content creation and influence", "influence, influencer, online presence, social media influence, content",
    "Matthew 5:14-16",
    "Jesus describes his followers as light that should be visible through good actions.",
    ["Influence carries responsibility and impact.", "Online honesty is as important as accuracy and kindness."],
    "Influence with integrity", "Create or share content that is truthful, useful and respectful.",
    ["What are my goals and values?", "Could this content harm or mislead others?"],
    [("Colossians 4:5-6", "Speak with grace and wisdom."), ("Philippians 4:8", "Focus on what is excellent and admirable.")])
add_guide("Envy and comparison", "envy, jealousy, comparison, comparison trap, covet",
    "James 3:14-16",
    "Selfish ambition and jealousy can disturb relationships and lead to disorder.",
    ["Comparison is often intensified by incomplete information.", "Gratitude and trusted community can shift attention."],
    "Notice and release envy", "Name what you want, thank God for what you have and seek a constructive goal.",
    ["What do I assume about another person's life?", "What is mine to do?"],
    [("1 Corinthians 13:4", "Love does not envy."), ("Galatians 6:4", "Test your own work rather than comparing it.")])
add_guide("Jealousy in relationships", "relationship jealousy, possessiveness, jealousy in love",
    "1 Corinthians 13:4",
    "Love is not possessive or jealous.",
    ["Jealous feelings may signal insecurity or fear, but they do not justify control.", "Trust is built through honesty and healthy boundaries."],
    "Build trust", "Communicate openly and avoid controlling or invasive behavior.",
    ["What fear is underneath the jealousy?", "What trustworthy action could build confidence?"],
    [("Song of Solomon 8:6", "Love is described as strong and committed."), ("Galatians 5:13", "Use freedom to serve rather than control.")])

# ----- Society, service and calling -----
add_guide("Race and reconciliation", "race, racism, racial justice, ethnicity, prejudice, equality",
    "Galatians 3:28",
    "Paul says that in Christ old divisions lose their status-separating power.",
    ["Biblical unity does not erase culture or experience.", "Reconciliation requires honest listening and action against injustice."],
    "Seek justice and unity", "Listen carefully, challenge prejudice and support fair treatment.",
    ["What voices need to be heard?", "What unjust barrier can I help remove?"],
    [("Acts 10:34-35", "God shows no favoritism."), ("James 2:1-9", "Judgment based on status is wrong.")])
add_guide("Immigration", "immigration, immigrant, migrant, refugee, stranger, asylum",
    "Leviticus 19:33-34",
    "God instructs his people to welcome and treat the foreigner with justice.",
    ["Scripture repeatedly connects care for strangers with the people's own experience of vulnerability.", "Compassion and responsible policy are different subjects that require thoughtful discernment."],
    "Welcome with wisdom", "Support humane treatment and practical help for people in transition.",
    ["What need is visible here?", "How can care be fair and lawful?"],
    [("Matthew 25:35", "Jesus identifies with strangers and those in need."), ("Hebrews 13:2", "Hospitality can have a lasting significance.")])
add_guide("Persecution", "persecution, persecution of christians, religious freedom, pressure",
    "Matthew 5:10-12",
    "Jesus blesses people who endure persecution for righteousness.",
    ["Believers should not provoke harm or disrespect others.", "Practical safety, advocacy and prayer can work together."],
    "Stand faithfully", "Keep integrity, seek safety and support those facing pressure.",
    ["What is my true witness?", "Who needs prayer or practical support?"],
    [("Acts 4:19-20", "The apostles choose obedience to God while facing pressure."), ("Hebrews 13:3", "Remember those who suffer.")])
add_guide("Politics and public life", "politics, government, public life, citizenship, civic duty, voting",
    "Jeremiah 29:7",
    "Exiles are told to seek the welfare of the city in which they live.",
    ["Christians may differ about policy and partisan choices.", "Scripture calls for truth, justice and concern for neighbors."],
    "Serve the common good", "Stay informed, weigh policies carefully and act without hatred.",
    ["Who is affected by this issue?", "What outcome reflects justice and love?"],
    [("Romans 13:1-7", "Government and civic responsibility are discussed seriously."), ("Micah 6:8", "Do justice, love mercy and walk humbly.")])
add_guide("Citizenship", "citizen, citizenship, country, nation, patriotism",
    "Acts 17:26",
    "God determines the times and boundaries of people and nations.",
    ["Loyalty to country can include honest reform.", "Christian identity also includes a wider community."],
    "Love neighbors responsibly", "Serve your community while resisting injustice and division.",
    ["How can I contribute to the common good?", "Where does my nation need truth or repair?"],
    [("Philippians 3:20", "Believers also have a citizenship in God's kingdom."), ("Romans 12:2", "Do not conform thoughtlessly to every pressure.")])
add_guide("Hospitality", "hospitality, welcome, guests, host, hosting",
    "Romans 12:13",
    "Believers are urged to practice hospitality and share with people in need.",
    ["Hospitality can be simple or elaborate.", "Healthy hospitality includes appropriate boundaries and safety."],
    "Welcome well", "Make a practical invitation or create a warm place for someone.",
    ["Who is new or isolated?", "What welcome would cost me very little and mean much?"],
    [("Hebrews 13:2", "Hospitality may bless both host and guest."), ("Luke 14:12-14", "Include people who cannot repay you.")])
add_guide("Serving at church", "church service, serving church, volunteer, volunteering, ministry",
    "Romans 12:6-8",
    "Different gifts are to be used faithfully for the good of the community.",
    ["Service should be sustainable and healthy.", "Ministry does not require neglecting family, work or rest."],
    "Serve within your gifts", "Choose one contribution that fits your abilities and season.",
    ["What am I equipped to do?", "What can I sustain faithfully?"],
    [("1 Peter 4:10", "Use your gifts to serve others."), ("Mark 10:45", "Greatness is shown through service.")])
add_guide("Church conflict", "church conflict, church disagreement, church split, church hurt",
    "Ephesians 4:1-3",
    "The church is called to unity through humility and patient love.",
    ["Church conflict requires truth, discernment and often wise mediation.", "Leaving may be necessary for safety or faithfulness."],
    "Seek peace and truth", "Speak respectfully, involve wise leaders and protect vulnerable people.",
    ["What is the real issue?", "What process could make truth and repair possible?"],
    [("Matthew 18:15-17", "Address serious harm in careful steps."), ("Galatians 6:1", "Restore gently while watching yourself.")])
add_guide("Doubt and deconstruction", "deconstruction, deconstructing, faith crisis, spiritual crisis, religious doubt",
    "John 20:24-31",
    "Jesus meets Thomas's honest doubt with evidence and presence.",
    ["Questions do not make someone faithless.", "A safe community and honest study can support a healthy search."],
    "Bring questions openly", "Name what no longer makes sense and seek patient, truthful conversation.",
    ["What changed?", "What sources can help me examine it carefully?"],
    [("Psalm 73", "A psalmist finds truth through honest struggle."), ("Mark 9:24", "Say, 'I believe; help my unbelief.'")])
add_guide("Discipleship", "discipleship, disciple, following jesus, spiritual growth",
    "Luke 9:23",
    "Jesus calls disciples to follow him, deny selfish control and live sacrificially.",
    ["Discipleship includes belief, community, obedience and practice.", "Growth is gradual and supported by grace."],
    "Follow one step at a time", "Choose a daily practice that helps you know and obey Jesus.",
    ["What habit will help me follow Jesus?", "Who can encourage me?"],
    [("Matthew 28:19-20", "Make disciples and teach obedience."), ("John 15:4-5", "Remain in Jesus to bear fruit.")])
add_guide("Prayer life", "prayer life, prayer habits, learn to pray, intercession",
    "Luke 11:1",
    "The disciples ask Jesus to teach them to pray.",
    ["Prayer can include praise, confession, petition and silence.", "A simple rhythm is more sustainable than occasional intensity."],
    "Build a prayer rhythm", "Set aside a small daily time and use Scripture or a simple pattern.",
    ["When could I pray consistently?", "What words or Scriptures help me begin?"],
    [("Psalm 145:18", "The Lord is near to all who call."), ("Romans 8:26", "The Spirit helps in weakness.")])
add_guide("Bible reading", "bible reading, scripture reading, read the bible, bible habits",
    "Psalm 119:105",
    "God's word is described as guidance for a person's path.",
    ["Reading regularly matters more than reading quickly.", "Context, prayer and community improve understanding."],
    "Read with attention", "Choose a passage, read it slowly and answer simple questions.",
    ["What is the text saying?", "What does it mean for my choices?"],
    [("2 Timothy 3:16-17", "Scripture trains people for faithful living."), ("Acts 17:11", "The Bereans examined Scripture carefully.")])
add_guide("Fasting", "fasting, fast, prayer and fasting, abstaining",
    "Isaiah 58:6-7",
    "God values fasting that leads to mercy and justice, not empty display.",
    ["Fasting can include food or other practices, but health and circumstances matter.", "Do not fast from food when it would be unsafe."],
    "Fast with purpose", "Pray and choose a safe, sincere practice that keeps attention on God and care for others.",
    ["What am I seeking from God?", "How can this practice help someone else?"],
    [("Matthew 6:16-18", "Fast without seeking human approval."), ("Joel 2:12-13", "Return to God with a sincere heart.")])


CHAPTERS = dict(BOOKS)
OT_COUNT = 39
STUDY_PLANS = {
    "life": {
        "title": "Life of Jesus",
        "description": "Mark and John · 37 days",
        "readings": [("Mark", c) for c in range(1, 17)] + [("John", c) for c in range(1, 22)],
    },
    "psalms": {
        "title": "Psalms for Everyday Life",
        "description": "Prayer, praise and trust · 15 days",
        "readings": [("Psalms", c) for c in [1, 8, 16, 23, 27, 34, 51, 63, 91, 103, 121, 139, 145, 150, 42]],
    },
    "wisdom": {
        "title": "Wisdom in Proverbs",
        "description": "Practical choices · 12 days",
        "readings": [("Proverbs", c) for c in [1, 2, 3, 4, 6, 8, 10, 15, 16, 27, 31, 22]],
    },
    "romans": {
        "title": "Romans Journey",
        "description": "Grace, faith and life · 16 days",
        "readings": [("Romans", c) for c in range(1, 17)],
    },
    "genesis": {
        "title": "Beginning with God",
        "description": "Creation and early faith · 12 days",
        "readings": [("Genesis", c) for c in [1, 2, 3, 12, 15, 22, 28, 37, 39, 45, 50, 6]],
    },
    "faith": {
        "title": "Growing in Faith",
        "description": "Core passages for new believers · 10 days",
        "readings": [("John", 3), ("John", 14), ("Romans", 8), ("1 Corinthians", 13),
                     ("Galatians", 5), ("Ephesians", 2), ("Philippians", 4),
                     ("Hebrews", 11), ("James", 1), ("1 John", 4)],
    },
    "prayer": {
        "title": "A Life of Prayer",
        "description": "Learning to talk with God · 14 days",
        "readings": [("Psalms", c) for c in [3, 5, 13, 23, 25, 27, 51, 63, 86, 119, 139, 142, 143, 145]],
    },
    "sermon": {
        "title": "Sermon on the Mount",
        "description": "Jesus' kingdom teachings · 3 days",
        "readings": [("Matthew", c) for c in [5, 6, 7]],
    },
    "hope": {
        "title": "Hope in Hard Times",
        "description": "Comfort, courage and restoration · 12 days",
        "readings": [("Psalms", c) for c in [34, 42, 71, 121]] +
                    [("Isaiah", c) for c in [40, 41, 43]] +
                    [("Lamentations", 3), ("Romans", 8), ("2 Corinthians", 4),
                     ("Hebrews", 11), ("Revelation", 21)],
    },
    "forgiveness": {
        "title": "Forgiveness and Freedom",
        "description": "Grace, confession and reconciliation · 10 days",
        "readings": [("Psalms", 51), ("Matthew", 18), ("Luke", 15), ("Luke", 17),
                     ("John", 8), ("Romans", 8), ("2 Corinthians", 5),
                     ("Ephesians", 4), ("Colossians", 3), ("1 John", 1)],
    },
    "fruit": {
        "title": "The Fruit of the Spirit",
        "description": "Character formed by God · 9 days",
        "readings": [("Galatians", 5), ("Philippians", 2), ("Colossians", 3),
                     ("Romans", 12), ("James", 3), ("1 Peter", 5),
                     ("Ephesians", 4), ("John", 15), ("2 Peter", 1)],
    },
    "relationships": {
        "title": "Healthy Relationships",
        "description": "Love, family and community · 12 days",
        "readings": [("Genesis", 2), ("Ecclesiastes", 4), ("Matthew", 5),
                     ("Matthew", 22), ("Luke", 10), ("John", 13), ("Romans", 12),
                     ("1 Corinthians", 13), ("Ephesians", 4), ("Ephesians", 5),
                     ("Philippians", 2), ("Colossians", 3)],
    },
    "gospel": {
        "title": "The Gospel of Mark",
        "description": "Jesus, servant and King · 16 days",
        "readings": [("Mark", c) for c in range(1, 17)],
    },
    "acts": {
        "title": "Acts of the Apostles",
        "description": "The early church · 28 days",
        "readings": [("Acts", c) for c in range(1, 29)],
    },
    "corinthians": {
        "title": "Life Together",
        "description": "A journey through 1 Corinthians · 16 days",
        "readings": [("1 Corinthians", c) for c in range(1, 17)],
    },
    "exodus": {
        "title": "From Bondage to Freedom",
        "description": "The story of Exodus · 20 days",
        "readings": [("Exodus", c) for c in range(1, 21)],
    },
    "minor": {
        "title": "The Prophets",
        "description": "Justice, mercy and faithfulness · 12 days",
        "readings": [("Hosea", 6), ("Amos", 5), ("Micah", 6), ("Habakkuk", 2),
                     ("Zephaniah", 3), ("Haggai", 1), ("Zechariah", 7),
                     ("Malachi", 3), ("Isaiah", 53), ("Jeremiah", 29),
                     ("Ezekiel", 36), ("Daniel", 6)],
    },
    "revelation": {
        "title": "Revelation and Renewal",
        "description": "Faithfulness and the final hope · 11 days",
        "readings": [("Revelation", c) for c in [1, 2, 3, 4, 5, 7, 12, 19, 20, 21, 22]],
    },
    "faithful_people": {
        "title": "People Who Showed Faith",
        "description": "A survey of trust, courage and faithfulness · 14 days",
        "readings": [("Genesis", 4), ("Genesis", 6), ("Genesis", 12), ("Genesis", 22),
                     ("Judges", 4), ("Judges", 6), ("Judges", 7), ("Judges", 13),
                     ("1 Samuel", 17), ("2 Samuel", 7), ("1 Kings", 18),
                     ("Daniel", 1), ("Daniel", 6), ("Hebrews", 11)],
    },
    "cain_abel": {
        "title": "Cain and Abel",
        "description": "Worship, jealousy and responsibility · 3 days",
        "readings": [("Genesis", 4), ("Hebrews", 11), ("1 John", 3)],
    },
    "noah": {
        "title": "Noah: Faith in a Troubled World",
        "description": "Obedience, the flood and God's covenant · 5 days",
        "readings": [("Genesis", 6), ("Genesis", 7), ("Genesis", 8),
                     ("Genesis", 9), ("Hebrews", 11)],
    },
    "abraham": {
        "title": "Abraham: Trusting God's Promise",
        "description": "A journey of promise and faith · 8 days",
        "readings": [("Genesis", 12), ("Genesis", 15), ("Genesis", 17),
                     ("Genesis", 18), ("Genesis", 21), ("Genesis", 22),
                     ("Romans", 4), ("Hebrews", 11)],
    },
    "deborah": {
        "title": "Deborah: Courageous Leadership",
        "description": "A judge and prophet who led Israel · 3 days",
        "readings": [("Judges", 4), ("Judges", 5), ("Hebrews", 11)],
    },
    "gideon": {
        "title": "Gideon: From Fear to Faith",
        "description": "God works through a reluctant leader · 4 days",
        "readings": [("Judges", 6), ("Judges", 7), ("Judges", 8), ("Hebrews", 11)],
    },
    "samson": {
        "title": "Samson: Strength and Weakness",
        "description": "A complicated story of calling and choices · 4 days",
        "readings": [("Judges", 13), ("Judges", 14), ("Judges", 15), ("Judges", 16)],
    },
    "david": {
        "title": "David: A Heart Turned Toward God",
        "description": "Courage, leadership, failure and repentance · 8 days",
        "readings": [("1 Samuel", 16), ("1 Samuel", 17), ("1 Samuel", 24),
                     ("2 Samuel", 7), ("2 Samuel", 11), ("2 Samuel", 12),
                     ("Psalms", 23), ("Psalms", 51)],
    },
    "daniel": {
        "title": "Daniel: Faithfulness in Exile",
        "description": "Prayer and courage under pressure · 6 days",
        "readings": [("Daniel", 1), ("Daniel", 2), ("Daniel", 3),
                     ("Daniel", 6), ("Daniel", 9), ("Daniel", 10)],
    },
    "kings": {
        "title": "Kings: Faithful and Failing Leaders",
        "description": "Solomon, Rehoboam, Ahab, Hezekiah and Josiah · 9 days",
        "readings": [("1 Kings", 3), ("1 Kings", 8), ("1 Kings", 11),
                     ("1 Kings", 12), ("1 Kings", 18), ("2 Kings", 18),
                     ("2 Kings", 19), ("2 Kings", 22), ("2 Kings", 23)],
    },
    "obadiah": {
        "title": "Obadiah: Prophet and Palace Official",
        "description": "Two biblical figures with the same name · 3 days",
        "readings": [("Obadiah", 1), ("1 Kings", 18), ("1 Kings", 19)],
    },
    "joseph": {
        "title": "Joseph: From Pit to Purpose",
        "description": "Integrity, forgiveness and providence · 7 days",
        "readings": [("Genesis", 37), ("Genesis", 39), ("Genesis", 40),
                     ("Genesis", 41), ("Genesis", 42), ("Genesis", 45), ("Genesis", 50)],
    },
    "moses": {
        "title": "Moses: Called to Lead",
        "description": "Rescue, leadership and learning to trust · 8 days",
        "readings": [("Exodus", 3), ("Exodus", 4), ("Exodus", 12), ("Exodus", 14),
                     ("Exodus", 16), ("Exodus", 19), ("Exodus", 32), ("Deuteronomy", 34)],
    },
    "joshua": {
        "title": "Joshua: Courage to Cross Over",
        "description": "Entering the land and choosing faithfulness · 6 days",
        "readings": [("Joshua", 1), ("Joshua", 2), ("Joshua", 3),
                     ("Joshua", 6), ("Joshua", 23), ("Joshua", 24)],
    },
    "ruth": {
        "title": "Ruth: Loyalty and New Beginnings",
        "description": "Faithfulness, kindness and redemption · 4 days",
        "readings": [("Ruth", 1), ("Ruth", 2), ("Ruth", 3), ("Ruth", 4)],
    },
    "esther": {
        "title": "Esther: Courage for Such a Time",
        "description": "Wisdom and courage in a dangerous moment · 6 days",
        "readings": [("Esther", 1), ("Esther", 2), ("Esther", 3),
                     ("Esther", 4), ("Esther", 7), ("Esther", 8)],
    },
    "women_faith": {
        "title": "Women of Faith",
        "description": "Miriam, Rahab, Deborah, Ruth, Hannah, Abigail, Esther, Mary and Priscilla · 12 days",
        "readings": [("Exodus", 15), ("Joshua", 2), ("Judges", 4), ("Ruth", 1),
                     ("Ruth", 2), ("1 Samuel", 1), ("1 Samuel", 25), ("Esther", 4),
                     ("Luke", 1), ("Luke", 2), ("John", 20), ("Acts", 18)],
    },
    "elijah": {
        "title": "Elijah and Elisha",
        "description": "Prophets who served during troubled times · 8 days",
        "readings": [("1 Kings", 17), ("1 Kings", 18), ("1 Kings", 19),
                     ("1 Kings", 21), ("2 Kings", 2), ("2 Kings", 4),
                     ("2 Kings", 5), ("2 Kings", 6)],
    },
    "nehemiah": {
        "title": "Nehemiah: Rebuilding Together",
        "description": "Prayer, perseverance and community · 5 days",
        "readings": [("Nehemiah", 1), ("Nehemiah", 2), ("Nehemiah", 4),
                     ("Nehemiah", 6), ("Nehemiah", 8)],
    },
    "peter": {
        "title": "Peter: Learning to Follow Jesus",
        "description": "Calling, failure, restoration and leadership · 7 days",
        "readings": [("Luke", 5), ("Matthew", 14), ("Luke", 22),
                     ("John", 21), ("Acts", 2), ("Acts", 10), ("1 Peter", 5)],
    },
    "paul": {
        "title": "Paul: A Life Changed by Grace",
        "description": "Conversion, mission and perseverance · 8 days",
        "readings": [("Acts", 9), ("Acts", 13), ("Acts", 16), ("Acts", 17),
                     ("Acts", 20), ("Acts", 27), ("Romans", 8), ("2 Timothy", 4)],
    },
    "job": {
        "title": "Job: Faith in Suffering",
        "description": "Grief, honest questions and trust · 6 days",
        "readings": [("Job", 1), ("Job", 2), ("Job", 3), ("Job", 19), ("Job", 38), ("Job", 42)],
    },
    "jonah": {
        "title": "Jonah: Mercy Beyond Borders",
        "description": "Running away, second chances and compassion · 4 days",
        "readings": [("Jonah", 1), ("Jonah", 2), ("Jonah", 3), ("Jonah", 4)],
    },
    "parables": {
        "title": "Stories Jesus Told",
        "description": "Parables about God's kingdom and our choices · 8 days",
        "readings": [("Matthew", 13), ("Luke", 10), ("Luke", 15), ("Luke", 16),
                     ("Luke", 18), ("Matthew", 20), ("Matthew", 25), ("Luke", 12)],
    },
    "miracles": {
        "title": "The Miracles of Jesus",
        "description": "Signs of compassion, authority and hope · 8 days",
        "readings": [("Mark", 1), ("Mark", 2), ("Mark", 4), ("Mark", 5),
                     ("Mark", 6), ("Mark", 8), ("John", 9), ("John", 11)],
    },
    "holy_spirit": {
        "title": "The Holy Spirit",
        "description": "The Spirit's presence, gifts and fruit · 7 days",
        "readings": [("John", 14), ("John", 15), ("John", 16), ("Acts", 2),
                     ("Acts", 10), ("Romans", 8), ("Galatians", 5)],
    },
    "covenants": {
        "title": "God's Covenants and Promises",
        "description": "Tracing God's promises through Scripture · 8 days",
        "readings": [("Genesis", 9), ("Genesis", 15), ("Genesis", 17),
                     ("Exodus", 19), ("2 Samuel", 7), ("Jeremiah", 31),
                     ("Luke", 22), ("Hebrews", 8)],
    },
    "early_church": {
        "title": "The Early Church",
        "description": "Worship, community, mission and service · 8 days",
        "readings": [("Acts", 2), ("Acts", 4), ("Acts", 6), ("Acts", 8),
                     ("Acts", 10), ("Acts", 15), ("1 Corinthians", 12), ("Ephesians", 4)],
    },
    "justice": {
        "title": "Justice, Mercy and Compassion",
        "description": "God's call to protect and serve our neighbors · 7 days",
        "readings": [("Isaiah", 1), ("Isaiah", 58), ("Amos", 5), ("Micah", 6),
                     ("Luke", 4), ("James", 2), ("Matthew", 25)],
    },
    "worship": {
        "title": "Worship in Every Season",
        "description": "Praise, gratitude and whole-life worship · 7 days",
        "readings": [("Psalms", 95), ("Psalms", 100), ("Psalms", 150),
                     ("John", 4), ("Romans", 12), ("Ephesians", 5), ("Revelation", 4)],
    },
    "last_week": {
        "title": "The Final Week of Jesus",
        "description": "From Jerusalem to the empty tomb · 7 days",
        "readings": [("Mark", 11), ("Mark", 12), ("Mark", 13), ("John", 13),
                     ("Mark", 14), ("Mark", 15), ("Mark", 16)],
    },
    "advent": {
        "title": "Promises of the Messiah",
        "description": "A Scripture journey toward the birth of Jesus · 7 days",
        "readings": [("Isaiah", 7), ("Isaiah", 9), ("Micah", 5),
                     ("Matthew", 1), ("Luke", 1), ("Luke", 2), ("John", 1)],
    },
    "spiritual_habits": {
        "title": "Habits for a Grounded Faith",
        "description": "Prayer, Scripture, fellowship and service · 8 days",
        "readings": [("Psalms", 1), ("Matthew", 6), ("Luke", 11), ("John", 15),
                     ("Acts", 2), ("Romans", 12), ("1 Timothy", 4), ("Hebrews", 10)],
    },
}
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
    if end is not None and not 1 <= end <= 999:
        return None
    reference = f"{book} {chapter}" + (f":{verse}" if verse else "") + (f"-{end}" if end else "")
    return {"book": book, "chapter": chapter, "verse": verse, "end": end,
            "reference": reference}


def choose_section(titles, verses, keywords):
    starts = sorted(titles)
    if not starts or not verses:
        return None
    terms = set(keywords)
    last_verse = max(v["verse"] for v in verses)
    sections = []
    for index, start in enumerate(starts):
        end = min(starts[index + 1] - 1, last_verse) if index + 1 < len(starts) else last_verse
        label = titles[start]
        label_terms = set(re.findall(r"[a-z0-9]+", label.lower()))
        score = sum(
            1 for term in terms
            if term in label_terms or term.rstrip("s") in label_terms
            or any(
                len(label_term) >= 4
                and (label_term.startswith(term[:4]) or term.startswith(label_term[:4]))
                for label_term in label_terms
            )
        )
        sections.append((score, start, end, label))
    score, start, end, label = max(sections, key=lambda section: (section[0], -section[1]))
    if score == 0:
        _, start, end, label = sections[0]
    return start, end, label


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"[’']", "", text.lower()))


def find_guide(query, ref):
    key = _plain(ref["reference"] if ref else query)
    for guide in GUIDES:
        if key == _plain(guide["title"]) or key == _plain(guide["passage"]):
            return guide

    matches = [
        guide for guide in GUIDES
        if key in {_plain(alias) for alias in guide["aliases"]}
    ]
    if matches:
        return min(matches, key=lambda guide: len(_plain(guide["title"])))
    return None


# Book codes used by the section-title service, in the same order as BOOKS
CODES = ("GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO "
         "ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL MAT "
         "MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE "
         "2PE 1JN 2JN 3JN JUD REV").split()



import html
from pathlib import Path

import streamlit as st


st.set_page_config(
    page_title="Bible Study",
    page_icon="📖",
    layout="wide",
    initial_sidebar_state="collapsed",
)

HIGHLIGHTS = {
    "gold": "#D7B466",
    "sage": "#7FA88A",
    "rose": "#C4788A",
    "sky": "#6EA3D4",
}
THEME_PALETTES = {
    "dark": {
        "bg": "#0E1B2A", "surface": "#162B40", "line": "#547A94",
        "ink": "#ECF6FC", "muted": "#A9C3D7", "accent": "#79C9F4",
        "highlights": HIGHLIGHTS,
    },
    "light": {
        "bg": "#EAF6FC", "surface": "#F7FBFE", "line": "#688FA8",
        "ink": "#102A3A", "muted": "#49677B", "accent": "#126C92",
        "highlights": {
            "gold": "#D4B65F", "sage": "#91B293",
            "rose": "#D99AA6", "sky": "#8DB5D8",
        },
    },
}


def init_state():
    defaults = {
        "loc": {"book": 42, "chapter": 1},
        "marks": {},
        "planDone": {},
        "activePlan": "life",
        "theme": "dark",
        "version": "web",
        "section_keywords": None,
        "focus": None,
        "end": None,
        "full_chapter": False,
        "plan_day": None,
        "edit_verse": None,
        "active_view": "📖 Read",
        "study": {
            "query": "",
            "result": None,
            "passages": [],
            "error": "",
            "deeper": False,
            "by_verse": False,
        },
        "selected_versions": ["kjv", "web", "bbe"],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if st.session_state.theme not in THEME_PALETTES:
        st.session_state.theme = "dark"
    if st.session_state.version not in VERSIONS:
        st.session_state.version = "web"


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_titles(book_index, chapter):
    url = f"https://bible.helloao.org/api/BSB/{CODES[book_index]}/{chapter}.json"
    try:
        response = httpx.get(url, timeout=10)
        response.raise_for_status()
        titles, waiting = {}, []
        for item in response.json()["chapter"]["content"]:
            if item["type"] == "heading":
                waiting.append(" ".join(
                    part for part in item["content"] if isinstance(part, str)
                ))
            elif item["type"] == "verse" and waiting:
                titles[item["number"]] = " — ".join(waiting)
                waiting = []
        return titles
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {}


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_verses(reference, version):
    try:
        response = httpx.get(
            f"https://bible-api.com/{reference}",
            params={"translation": version},
            timeout=20,
        )
        if response.status_code == 404:
            raise RuntimeError("Passage not found. Check the chapter and verse numbers.")
        if response.status_code == 429:
            raise RuntimeError("The Bible text service is busy. Try again in a moment.")
        response.raise_for_status()
        verses = response.json()["verses"]
        if not verses or not all(
            isinstance(verse["verse"], int) and isinstance(verse["text"], str)
            for verse in verses
        ):
            raise ValueError
        return [
            {"verse": verse["verse"], "text": " ".join(verse["text"].split())}
            for verse in verses
        ]
    except RuntimeError:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise RuntimeError(
            "Couldn’t get the Bible text. Check your connection and try again."
        ) from error


def mark_key(book, chapter, version, verse):
    return f"{book}|{chapter}|{version}|{verse}"


def set_location(book, chapter, verse=None, end=None, section_keywords=None,
                 full_chapter=False, plan_day=None, version=None):
    st.session_state.loc = {
        "book": next(i for i, item in enumerate(BOOKS) if item[0] == book),
        "chapter": chapter,
    }
    if version is not None:
        st.session_state.version = version
        st.session_state.reader_version = version
    st.session_state.focus = verse
    st.session_state.end = end
    st.session_state.section_keywords = section_keywords
    st.session_state.full_chapter = full_chapter
    st.session_state.plan_day = plan_day
    st.session_state.active_view = "📖 Read"


def passage_reference():
    book = BOOKS[st.session_state.loc["book"]][0]
    chapter = st.session_state.loc["chapter"]
    focus, end = st.session_state.focus, st.session_state.end
    if focus is None:
        return f"{book} {chapter}"
    return f"{book} {chapter}:{focus}" + (f"-{end}" if end else "")


def chapter_data():
    book_index = st.session_state.loc["book"]
    book = BOOKS[book_index][0]
    chapter = st.session_state.loc["chapter"]
    verses = fetch_verses(f"{book} {chapter}", st.session_state.version)
    titles = fetch_titles(book_index, chapter)
    focus = st.session_state.focus
    end = st.session_state.end

    section_keywords = st.session_state.section_keywords
    if section_keywords and not st.session_state.full_chapter:
        section = choose_section(titles, verses, section_keywords)
        if section:
            focus, end, section_title = section
            st.session_state.focus, st.session_state.end = focus, end
        else:
            section_title = None
    else:
        section_title = None

    if focus is not None:
        verses = [v for v in verses if focus <= v["verse"] <= (end or focus)]
        titles = {n: title for n, title in titles.items()
                  if focus <= n <= (end or focus)}
    return book, chapter, verses, titles, section_title


def render_theme():
    palette = THEME_PALETTES[st.session_state.theme]
    st.markdown(
        f"""
        <style>
        :root {{ color-scheme: {st.session_state.theme}; }}
        [data-testid="stAppViewContainer"], [data-testid="stHeader"] {{
            background: {palette['bg']};
            color: {palette['ink']};
        }}
        .st-key-theme_toggle {{
            position: fixed !important;
            right: 1.25rem !important;
            top: 3.25rem !important;
            width: 2.5rem !important;
            z-index: 1000;
        }}
        .st-key-theme_toggle button {{
            align-items: center;
            background: transparent !important;
            border: 0 !important;
            border-radius: 50% !important;
            color: {palette['accent']} !important;
            height: 2.5rem !important;
            justify-content: center;
            padding: 0 !important;
            width: 2.5rem !important;
        }}
        .st-key-theme_toggle button:hover:not(:disabled) {{
            background: {palette['surface']} !important;
        }}
        .st-key-theme_toggle button:focus-visible {{
            outline: 2px solid {palette['accent']} !important;
            outline-offset: 3px;
        }}
        [data-testid="stSidebar"] {{
            background: {palette['surface']};
            color: {palette['ink']};
            border-right: 1px solid {palette['line']};
        }}
        [data-testid="stMain"] .block-container {{
            max-width: none;
            padding: 0.75rem 1.5rem 8rem;
        }}
        [data-testid="stMarkdownContainer"] h1,
        [data-testid="stMarkdownContainer"] h2,
        [data-testid="stMarkdownContainer"] h3 {{
            color: {palette['ink']} !important;
            font-family: Georgia, "Times New Roman", serif;
            letter-spacing: -0.02em;
        }}
        [data-testid="stMarkdownContainer"] h1 {{
            color: {palette['accent']} !important;
            font-size: clamp(2.2rem, 3.5vw, 2.8rem);
            line-height: 1.12;
        }}
        .st-key-choose_passage button {{
            background: transparent !important;
            border: 0 !important;
            color: {palette['muted']} !important;
            font-size: 0.95rem !important;
            font-weight: 400 !important;
            min-height: 0 !important;
            padding: 0 !important;
        }}
        .st-key-choose_passage button:hover:not(:disabled) {{
            color: {palette['accent']} !important;
        }}
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stWidgetLabel"],
        [data-testid="stWidgetLabel"] p {{
            color: {palette['ink']} !important;
        }}
        [data-testid="stCaptionContainer"] p {{
            color: {palette['muted']} !important;
        }}
        [data-testid="stSidebar"] h1 {{
            font-size: 1.7rem;
        }}
        [data-testid="stSelectbox"] [role="group"],
        [data-testid="stMultiSelect"] [role="group"] {{
            background: {palette['surface']} !important;
            border: 1px solid {palette['line']} !important;
            border-radius: 0.65rem;
        }}
        [data-testid="stSelectbox"] [role="combobox"],
        [data-testid="stMultiSelect"] [role="combobox"],
        [data-testid="stTextInput"] input,
        [data-testid="stTextArea"] textarea {{
            background: transparent !important;
            color: {palette['ink']} !important;
        }}
        [data-testid="stSelectbox"] [role="group"]:focus-within,
        [data-testid="stMultiSelect"] [role="group"]:focus-within,
        [data-testid="stTextInput"] input:focus,
        [data-testid="stTextArea"] textarea:focus {{
            border-color: {palette['accent']} !important;
            box-shadow: 0 0 0 1px {palette['accent']};
        }}
        [data-testid="stSelectbox"] button,
        [data-testid="stMultiSelect"] button {{
            background: transparent !important;
            color: {palette['muted']} !important;
        }}
        [data-testid="stBaseButton-secondary"] {{
            background: {palette['surface']} !important;
            border: 1px solid {palette['line']} !important;
            border-radius: 0.65rem !important;
            color: {palette['ink']} !important;
        }}
        [data-testid="stBaseButton-secondary"] * {{
            color: inherit !important;
        }}
        [data-testid="stBaseButton-secondary"]:hover:not(:disabled) {{
            background: {palette['line']} !important;
            border-color: {palette['accent']} !important;
        }}
        [data-testid="stBaseButton-primary"] {{
            background: {palette['accent']} !important;
            border: 1px solid {palette['accent']} !important;
            border-radius: 0.65rem !important;
            color: {palette['bg']} !important;
        }}
        [data-testid="stBaseButton-primary"] * {{
            color: inherit !important;
        }}
        [data-testid="stBaseButton-primary"]:hover:not(:disabled) {{
            filter: brightness(1.08);
        }}
        [data-testid="stBaseButton-secondary"]:disabled,
        [data-testid="stBaseButton-primary"]:disabled {{
            opacity: 0.55;
        }}
        [data-testid="stBaseButton-secondary"]:focus-visible,
        [data-testid="stBaseButton-primary"]:focus-visible,
        [data-testid="stRadioOption"]:focus-visible {{
            outline: 2px solid {palette['accent']} !important;
            outline-offset: 2px;
        }}
        [data-testid="stCheckbox"] label > div:not([visibility]) {{
            background: {palette['surface']} !important;
            border-color: {palette['line']} !important;
        }}
        [data-testid="stCheckbox"] input[type="checkbox"] {{
            accent-color: {palette['accent']};
        }}
        [data-testid="stProgressBarTrack"] {{
            background: {palette['line']} !important;
        }}
        [data-testid="stProgressBarTrack"] > div {{
            background: {palette['accent']} !important;
        }}
        a {{
            color: {palette['accent']} !important;
        }}
        .bible-verse {{
            color: {palette['ink']};
            font-family: Georgia, serif;
            font-size: clamp(1.15rem, 1.55vw, 1.55rem);
            line-height: 1.55;
            padding: 0.35rem 0.25rem;
            border-radius: 0.35rem;
            overflow-wrap: anywhere;
        }}
        .bible-verse sup {{
            color: {palette['accent']};
            font-family: Arial, sans-serif;
            font-size: 0.62em;
            margin-right: 1.9rem;
            vertical-align: 0.25em;
        }}
        .section-title {{
            color: {palette['accent']};
            font-family: Georgia, serif;
            font-size: 1.3rem;
            font-weight: 600;
            margin: 0.9rem 0 0.25rem 0;
            padding-left: 2.8rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.dialog("Choose a book and chapter", width="small")
def book_picker():
    selected_book = st.selectbox(
        "Book",
        range(len(BOOKS)),
        format_func=lambda index: BOOKS[index][0],
        index=st.session_state.loc["book"],
        key="picker_book",
    )
    chapter_count = BOOKS[selected_book][1]
    current_chapter = (
        st.session_state.loc["chapter"]
        if selected_book == st.session_state.loc["book"] else 1
    )
    selected_chapter = st.selectbox(
        "Chapter",
        range(1, chapter_count + 1),
        index=min(current_chapter, chapter_count) - 1,
        key="picker_chapter",
    )
    if st.button("Open chapter", type="primary", use_container_width=True):
        st.session_state.loc = {
            "book": selected_book, "chapter": selected_chapter,
        }
        st.session_state.focus = None
        st.session_state.end = None
        st.session_state.section_keywords = None
        st.session_state.full_chapter = False
        st.session_state.plan_day = None
        st.rerun()


@st.dialog("Verse tools", width="medium")
def verse_editor(number, verse_text, book, chapter, version):
    st.markdown(f"### {book} {chapter}:{number}")
    st.markdown(verse_text)
    key = mark_key(book, chapter, version, number)
    mark = st.session_state.marks.get(key, {})
    palette = THEME_PALETTES[st.session_state.theme]
    st.caption("Highlight")
    cols = st.columns(4)
    for column, (name, color) in zip(cols, palette["highlights"].items()):
        label = f"{'✓ ' if mark.get('color') == name else ''}{name.title()}"
        if column.button(label, key=f"color_{key}_{name}", use_container_width=True):
            updated = dict(mark)
            updated["color"] = None if mark.get("color") == name else name
            updated["text"] = verse_text
            if updated.get("color") or updated.get("note"):
                st.session_state.marks[key] = updated
            else:
                st.session_state.marks.pop(key, None)
            st.rerun()
        column.markdown(
            f"<div style='height:5px;border-radius:4px;background:{color};"
            "margin-top:-0.5rem'></div>",
            unsafe_allow_html=True,
        )

    note = st.text_area(
        "Personal note",
        value=mark.get("note", ""),
        placeholder="Write a note on this verse",
        key=f"note_{key}",
    )
    left, right = st.columns(2)
    if left.button("Save note", type="primary", use_container_width=True):
        updated = dict(st.session_state.marks.get(key, {}))
        updated["text"] = verse_text
        updated["note"] = note.strip() or None
        if updated.get("color") or updated.get("note"):
            st.session_state.marks[key] = updated
        else:
            st.session_state.marks.pop(key, None)
        st.session_state.edit_verse = None
        st.rerun()
    if right.button("Remove highlight and note", use_container_width=True):
        st.session_state.marks.pop(key, None)
        st.session_state.edit_verse = None
        st.rerun()

    st.caption("Use the copy icon to copy the reference and verse.")
    st.code(f"{book} {chapter}:{number} — {verse_text}", language=None)


def change_chapter(delta):
    loc = st.session_state.loc
    if st.session_state.plan_day is not None:
        plan_id = st.session_state.activePlan
        readings = STUDY_PLANS[plan_id]["readings"]
        day = st.session_state.plan_day + delta
        if 0 <= day < len(readings):
            book, chapter = readings[day]
            st.session_state.plan_day = day
            set_location(book, chapter, section_keywords=st.session_state.section_keywords,
                         plan_day=day)
        return

    book_index, chapter = loc["book"], loc["chapter"] + delta
    if 1 <= chapter <= BOOKS[book_index][1]:
        loc["chapter"] = chapter
    elif chapter < 1 and book_index > 0:
        st.session_state.loc = {
            "book": book_index - 1, "chapter": BOOKS[book_index - 1][1],
        }
    elif chapter > BOOKS[book_index][1] and book_index < len(BOOKS) - 1:
        st.session_state.loc = {"book": book_index + 1, "chapter": 1}
    st.session_state.focus = None
    st.session_state.end = None


def render_reader():
    book = BOOKS[st.session_state.loc["book"]][0]
    chapter = st.session_state.loc["chapter"]
    st.title(f"{book} {chapter}")
    reader_version = st.session_state.get("reader_version", st.session_state.version)
    if reader_version not in VERSIONS:
        reader_version = st.session_state.version
        st.session_state.reader_version = reader_version
    st.session_state.version = reader_version
    if st.button(
        f"{VERSIONS[reader_version]} · tap to choose a book or chapter",
        key="choose_passage",
        type="tertiary",
        help="Choose a book and chapter",
    ):
        book_picker()

    selected_version = st.segmented_control(
        "Select a Bible translation",
        options=list(VERSIONS),
        format_func=lambda code: code.upper(),
        default=reader_version,
        key="reader_version",
        required=True,
        label_visibility="collapsed",
        wrap=False,
    )
    if selected_version is not None:
        st.session_state.version = selected_version
    selector_palette = THEME_PALETTES[st.session_state.theme]
    st.html(
        f"""
        <style>
        .st-key-reader_version [role="radiogroup"] {{ gap: 0.5rem; }}
        .st-key-reader_version button[role="radio"] {{
            background: {selector_palette['surface']} !important;
            border: 1px solid {selector_palette['line']} !important;
            border-radius: 999px !important;
            color: {selector_palette['muted']} !important;
            padding: 0.35rem 0.8rem !important;
        }}
        .st-key-reader_version button[role="radio"] * {{
            color: inherit !important;
        }}
        .st-key-reader_version button[role="radio"][aria-checked="true"] {{
            background: {selector_palette['accent']} !important;
            border-color: {selector_palette['accent']} !important;
            color: {selector_palette['bg']} !important;
            font-weight: 600;
        }}
        .st-key-reader_version button[role="radio"]:hover:not(:disabled) {{
            border-color: {selector_palette['accent']} !important;
        }}
        .st-key-reader_version button[role="radio"]:focus-visible {{
            outline: 2px solid {selector_palette['accent']} !important;
            outline-offset: 3px;
        }}
        </style>
        """
    )
    try:
        with st.spinner("Loading passage…"):
            book, chapter, verses, titles, section_title = chapter_data()
    except RuntimeError as error:
        st.error(str(error))
        if st.button("Retry"):
            st.rerun()
        return

    if section_title:
        st.caption(f"Focused section: {section_title}")
    if st.session_state.section_keywords:
        label = "Show full chapter" if not st.session_state.full_chapter else "Show focused passage"
        if st.button(label):
            st.session_state.full_chapter = not st.session_state.full_chapter
            st.rerun()

    if not verses:
        st.warning("No verses were returned for this passage.")
    palette = THEME_PALETTES[st.session_state.theme]
    for verse in verses:
        number = verse["verse"]
        key = mark_key(book, chapter, st.session_state.version, number)
        mark = st.session_state.marks.get(key, {})
        if number in titles:
            st.markdown(
                f"<div class='section-title'>{html.escape(titles[number])}</div>",
                unsafe_allow_html=True,
            )
        left, right = st.columns(
            [1, 0.1], vertical_alignment="center", wrap=False
        )
        background = palette["highlights"].get(mark.get("color"))
        background_style = f"{background}33" if background else "transparent"
        left.markdown(
            f"<div class='bible-verse' style='background:{background_style}'>"
            f"<sup>{number}</sup>&nbsp;"
            f"{html.escape(verse['text'].strip())}</div>",
            unsafe_allow_html=True,
        )
        if mark.get("note"):
            left.caption(f"Note: {mark['note']}")
        if right.button(
            "",
            key=f"edit_{key}",
            help="Highlight or add a note",
            type="tertiary",
            icon=":material/edit:",
        ):
            st.session_state.edit_verse = number
            st.rerun()

    if st.session_state.edit_verse is not None:
        selected = next(
            (verse for verse in verses
             if verse["verse"] == st.session_state.edit_verse),
            None,
        )
        if selected:
            verse_editor(
                selected["verse"], selected["text"].strip(),
                book, chapter, st.session_state.version,
            )
        else:
            st.session_state.edit_verse = None

def render_study():
    st.title("Study")
    pending_query = st.session_state.pop("study_pending", None)
    if pending_query:
        st.session_state.study["query"] = pending_query
    with st.form("study_form"):
        query = st.text_input(
            "Topic or passage",
            value=st.session_state.study["query"],
            placeholder="forgiveness, or Romans 8:1-11",
        )
        selected_versions = st.multiselect(
            "Translations to compare",
            options=list(VERSIONS),
            default=st.session_state.selected_versions,
            format_func=lambda code: code.upper(),
        )
        submitted = st.form_submit_button("Study this", type="primary")
    st.session_state.selected_versions = selected_versions or ["web"]

    if submitted or pending_query:
        if pending_query:
            query = pending_query
        st.session_state.study.update(
            query=query.strip(), result=None, passages=[], error=""
        )
        ref = parse_ref(query.strip())
        guide = find_guide(query.strip(), ref)
        looks_like_ref = re.search(r"\d+\s*[:–-]|^.*[A-Za-z]\s*\d+$", query.strip())
        if not ref and not guide and looks_like_ref:
            st.session_state.study["error"] = (
                "Check the reference and try a format like John 3:16-21."
            )
        else:
            passage = ref["reference"] if ref else guide["passage"] if guide else None
            st.session_state.study.update(result=guide, ref=passage)
            if passage:
                with st.spinner("Loading study passages…"):
                    for version in st.session_state.selected_versions:
                        try:
                            verses = fetch_verses(passage, version)
                            st.session_state.study["passages"].append({
                                "version": version,
                                "name": VERSIONS[version],
                                "verses": verses,
                            })
                        except RuntimeError as error:
                            st.session_state.study["error"] += (
                                f"{version.upper()}: {error} "
                            )
            elif not guide:
                st.session_state.study["error"] = (
                    "Try a guided topic below, or enter a passage to compare translations."
                )

    study = st.session_state.study
    if study.get("error"):
        st.warning(study["error"])
    result = study.get("result")
    passages = study.get("passages", [])
    if result:
        st.subheader(result["title"])
        st.caption("Guided study")
        if st.button(f"Read {result['passage']}"):
            parsed = parse_ref(result["passage"])
            set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"])
            st.rerun()
        study["deeper"] = st.toggle(
            "Go deeper", value=study["deeper"], key="study_deeper"
        )
        st.markdown("#### What it means, in simple words")
        st.write(result["meaning"])
        if study["deeper"]:
            st.markdown("#### Study notes")
            for item in result["notes"]:
                st.markdown(f"- {item}")
        st.markdown(f"#### Lesson: {result['lesson']['title']}")
        st.write(result["lesson"]["body"])
        for item in result["lesson"]["apply"]:
            st.markdown(f"- {item}")
        st.markdown("#### Related scriptures")
        for related in result["related"]:
            with st.container(border=True):
                st.markdown(f"**{related['ref']}**")
                st.write(related["why"])
                if st.button(f"Read {related['ref']}", key=f"related_{related['ref']}"):
                    parsed = parse_ref(related["ref"])
                    if parsed:
                        set_location(
                            parsed["book"], parsed["chapter"],
                            parsed["verse"], parsed["end"],
                        )
                        st.rerun()

    if passages:
        st.markdown("#### The passage in each version")
        ref = study.get("ref")
        if ref and st.button(f"Read {ref} in context"):
            parsed = parse_ref(ref)
            if parsed:
                set_location(parsed["book"], parsed["chapter"], parsed["verse"], parsed["end"])
                st.rerun()
        by_verse = st.toggle(
            "Compare verse by verse", value=study["by_verse"], key="by_verse_toggle"
        )
        study["by_verse"] = by_verse
        if by_verse and len(passages) > 1:
            numbers = sorted({
                verse["verse"] for passage in passages for verse in passage["verses"]
            })
            for number in numbers:
                with st.container(border=True):
                    st.markdown(f"**Verse {number}**")
                    for passage in passages:
                        verse_text = next(
                            (v["text"].strip() for v in passage["verses"]
                             if v["verse"] == number),
                            "Verse unavailable",
                        )
                        st.caption(passage["name"])
                        st.write(verse_text)
        else:
            for passage in passages:
                with st.container(border=True):
                    st.markdown(f"**{passage['name']}**")
                    st.write(" ".join(v["text"].strip() for v in passage["verses"]))
        st.markdown("#### Questions for comparing translations")
        st.markdown(
            "- Which words differ? Do the differences change the main idea?\n"
            "- What do the verses before and after this passage add?"
        )

    if not result and not passages:
        st.markdown("#### Guided topics")
        for guide in GUIDES:
            with st.container(border=True):
                st.markdown(f"**{guide['title']}** · {guide['passage']}")
                if st.button("Study this topic", key=f"guide_{guide['title']}"):
                    st.session_state.study_pending = guide["title"]
                    st.session_state.active_view = "🔎 Study"
                    st.rerun()


def render_saved():
    st.title("Saved verses")
    if not st.session_state.marks:
        st.info("Nothing saved yet. Open a verse in Read to highlight it or add a note.")
        return
    for key, mark in sorted(st.session_state.marks.items()):
        book, chapter, version, verse = key.split("|")
        with st.container(border=True):
            st.markdown(f"**{book} {chapter}:{verse}** · {VERSIONS.get(version, version)}")
            st.write(mark.get("text", ""))
            if mark.get("note"):
                st.caption(mark["note"])
            if st.button("Open verse", key=f"saved_{key}"):
                set_location(book, int(chapter), int(verse), version=version)
                st.rerun()


def render_plan():
    st.title("Reading plans")
    plan_ids = list(STUDY_PLANS)
    active = st.selectbox(
        "Choose a study plan",
        options=plan_ids,
        index=plan_ids.index(st.session_state.activePlan)
        if st.session_state.activePlan in plan_ids else 0,
        format_func=lambda plan_id: STUDY_PLANS[plan_id]["title"],
    )
    st.session_state.activePlan = active
    plan = STUDY_PLANS[active]
    readings = plan["readings"]
    done = st.session_state.planDone.setdefault(active, [])
    st.markdown(f"### {plan['title']}")
    st.write(plan["description"])
    st.progress(len(done) / len(readings), text=f"{len(done)} of {len(readings)} readings complete")
    st.caption(
        "Each day opens a focused section. You can switch to the full chapter in Read."
    )
    excluded = {"a", "an", "and", "as", "by", "day", "days", "for", "from",
                "in", "of", "on", "the", "through", "to", "with"}
    focus_words = {
        re.sub(r"[^a-z0-9]", "", word)
        for word in re.findall(
            r"[a-z0-9]+",
            f"{active} {plan['title']} {plan['description']}".lower(),
        )
        if word not in excluded and len(word) > 2
    }
    st.markdown("#### Daily readings")
    for day, (book, chapter) in enumerate(readings):
        with st.container(border=True):
            checked = st.checkbox(
                f"Day {day + 1} · {book} {chapter}",
                value=day in done,
                key=f"plan_{active}_{day}",
            )
            if checked and day not in done:
                done.append(day)
            elif not checked and day in done:
                done.remove(day)
            if st.button(
                f"Read focused passage — {book} {chapter}",
                key=f"read_plan_{active}_{day}",
            ):
                set_location(
                    book, chapter, section_keywords=sorted(focus_words), plan_day=day
                )
                st.rerun()


def chapter_navigation_disabled():
    plan_day = st.session_state.plan_day
    if plan_day is not None:
        readings = STUDY_PLANS[st.session_state.activePlan]["readings"]
        return plan_day <= 0, plan_day >= len(readings) - 1

    book_index = st.session_state.loc["book"]
    chapter = st.session_state.loc["chapter"]
    return (
        book_index == 0 and chapter == 1,
        book_index == len(BOOKS) - 1 and chapter == BOOKS[book_index][1],
    )


def render_bottom_navigation():
    nav_options = {
        "📖 Read": ":material/menu_book: Read",
        "🔎 Study": ":material/search: Study",
        "🔖 Saved": ":material/bookmark: Saved",
        "✅ Plan": ":material/checklist: Plan",
    }
    if st.session_state.nav_widget not in nav_options:
        st.session_state.nav_widget = "📖 Read"

    palette = THEME_PALETTES[st.session_state.theme]
    st.html(
        f"""
        <style>
        .st-key-bottom_navigation_bar {{
            background: {palette['surface']};
            border-top: 1px solid {palette['line']};
            box-sizing: border-box;
            min-width: calc(100% + 2rem) !important;
            margin-left: -1rem;
            padding: 0.25rem 1.5rem 0.5rem;
            width: calc(100% + 2rem) !important;
        }}
        .stBottom > div {{
            background: {palette['bg']} !important;
        }}
        [data-testid="stBottomBlockContainer"] {{
            padding-bottom: 0 !important;
        }}
        html, body {{ background: {palette['surface']}; }}
        .st-key-bottom_previous button,
        .st-key-bottom_next button {{
            background: transparent !important;
            border-color: {palette['muted']} !important;
            border-radius: 999px !important;
            color: {palette['accent']} !important;
        }}
        .st-key-nav_widget [role="radiogroup"] {{
            background: transparent !important;
            gap: 0.35rem;
            justify-content: space-around;
            width: 100%;
        }}
        .st-key-nav_widget button[role="radio"] {{
            background: transparent !important;
            border: 1px solid transparent !important;
            border-radius: 0.8rem !important;
            color: {palette['muted']} !important;
            flex: 1;
            min-height: 4.75rem;
            padding: 0.3rem 0.35rem !important;
        }}
        .st-key-nav_widget button[role="radio"] * {{
            color: inherit !important;
        }}
        .st-key-nav_widget button[role="radio"] > div > span:first-child {{
            align-items: center;
            display: flex !important;
            flex-direction: column;
            gap: 0.2rem;
        }}
        .st-key-nav_widget button[role="radio"] p {{
            margin: 0;
        }}
        .st-key-nav_widget button[role="radio"] span[aria-hidden="true"] {{
            font-size: 1.3rem;
        }}
        .st-key-nav_widget button[role="radio"][aria-checked="true"] {{
            background: transparent !important;
            border-color: transparent !important;
            color: {palette['ink']} !important;
            font-weight: 600;
        }}
        .st-key-nav_widget button[role="radio"][aria-checked="true"] span[aria-hidden="true"] {{
            align-items: center;
            background: {palette['accent']};
            border-radius: 999px;
            color: {palette['bg']} !important;
            display: inline-flex;
            justify-content: center;
            padding: 0.4rem 1.65rem;
        }}
        .st-key-nav_widget button[role="radio"]:focus-visible,
        .st-key-bottom_previous button:focus-visible,
        .st-key-bottom_next button:focus-visible {{
            outline: 2px solid {palette['accent']} !important;
            outline-offset: 3px;
        }}
        </style>
        """
    )

    with st.bottom:
        with st.container(key="bottom_navigation_bar", gap="small"):
            if st.session_state.nav_widget == "📖 Read":
                previous_disabled, next_disabled = chapter_navigation_disabled()
                previous, next_chapter = st.columns(2, gap="small", wrap=False)
                if previous.button(
                    "Previous chapter",
                    key="bottom_previous",
                    width="stretch",
                    disabled=previous_disabled,
                ):
                    change_chapter(-1)
                    st.rerun()
                if next_chapter.button(
                    "Next chapter",
                    key="bottom_next",
                    width="stretch",
                    disabled=next_disabled,
                ):
                    change_chapter(1)
                    st.rerun()

            selected_view = st.segmented_control(
                "Navigate",
                options=list(nav_options),
                format_func=lambda view: nav_options[view],
                key="nav_widget",
                required=True,
                label_visibility="collapsed",
                width="stretch",
                wrap=False,
            )
    return selected_view or st.session_state.nav_widget


def toggle_theme():
    st.session_state.theme = (
        "light" if st.session_state.theme == "dark" else "dark"
    )


def main():
    init_state()
    if st.session_state.active_view:
        st.session_state.nav_widget = st.session_state.active_view
        st.session_state.active_view = None
    render_theme()
    st.title("Bible Study", icon=":material/menu_book:")
    st.button(
        "",
        key="theme_toggle",
        icon=":material/light_mode:" if st.session_state.theme == "dark"
        else ":material/dark_mode:",
        help="Switch to light mode" if st.session_state.theme == "dark"
        else "Switch to dark mode",
        type="tertiary",
        on_click=toggle_theme,
    )
    nav = render_bottom_navigation()
    if nav == "📖 Read":
        render_reader()
    elif nav == "🔎 Study":
        render_study()
    elif nav == "🔖 Saved":
        render_saved()
    else:
        render_plan()


if __name__ == "__main__":
    main()
