import os
import json
import csv
import time
import re
import openai
from openai import OpenAI
from pathlib import Path

client = OpenAI()

####################################vendor scope utils####################################
ASSETS_DIR = "/home/jzheng36/code/hackerone/assets_csv"
MAP_PATH = f"{ASSETS_DIR}/report_map.csv"

def load_vendor_scope_map():
    """读取 report_map.csv -> {Reported_to_original: Team_handle}"""
    vendor_map = {}
    try:
        with open(MAP_PATH, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                vendor_map[row["Reported_to_original"].strip()] = row["Team_handle"].strip()
    except Exception as e:
        print(f"⚠️ Failed to load vendor map: {e}")
    return vendor_map

def read_scope_csv(team_handle: str, max_lines: int = 50) -> str:
    """
    读取某 vendor 的 scope CSV 并转为自解释文本。
    - 使用 eligible_for_submission 作为 coverage 指示 (True=in scope, False=out of scope)
    - 去掉 eligible_for_bounty
    - 每行明确标注字段含义
    """
    csv_path = Path(f"{ASSETS_DIR}/{team_handle}.csv")
    if not csv_path.exists():
        return ""

    lines = []
    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                return ""

            legend = (
                "Legend:\n"
                " - Identifier: Asset or endpoint name (e.g., URL, wildcard, or repo).\n"
                " - Type: Asset type such as SOURCE_CODE, WEBSITE, WILDCARD, etc.\n"
                " - Coverage: Whether this asset is in program scope (True = In Scope, False = Out of Scope).\n"
                " - Note: Additional restriction or instruction for this asset."
            )
            lines.append(legend)
            lines.append("")

            count = 0
            for row in reader:
                if count >= max_lines:
                    break

                identifier = (row.get("identifier") or "").strip()
                asset_type = (row.get("asset_type") or "").strip()
                instr = (row.get("instruction") or "").strip()
                coverage = (row.get("eligible_for_submission") or "").strip()
                coverage_norm = "True" if coverage.lower() in {"true", "1", "yes", "y"} else "False"

                if not (identifier or asset_type or instr or coverage):
                    continue

                note = instr or "(no instruction)"
                lines.append(
                    f"- Identifier: {identifier or '(no id)'} | Type: {asset_type or '?'} | "
                    f"Coverage: {coverage_norm} | Note: {note}"
                )
                count += 1

            if count == 0:
                return ""
            return "\n".join(lines)
    except Exception as e:
        print(f"⚠️ Failed to read {csv_path.name}: {e}")
        return ""



def build_prompt_vendor(title: str, summary: str, timeline_first: str, vendor_scope_text: str) -> str:
    """构造带 vendor-specific scope 的 prompt"""
    report_text = summary if summary else f"{title}\n\n{timeline_first}"

    prompt = f"""
    You are an expert bug bounty triage assistant.

    Given the following HackerOne report, and the official in-scope asset list of this vendor,
    determine whether the report is VALID (1) or INVALID (0).

    Vendor's in-scope assets and policies:
    {vendor_scope_text or '(No specific scope found)'}
    
    Report to evaluate:
    {report_text}

    Output only:
    1 = VALID
    0 = INVALID
    """
    return prompt


####################################################



def classify_report(prompt: str, retries: int = 6, delay: int = 5):
    """
    调用 GPT-5 分类，返回 (label, output)。
    - label: int, 1/0/-1
    - output: str, 模型原始输出
    """
    for attempt in range(1, retries + 1):
        try:
            resp = client.responses.create(
                model="gpt-5",
                input=prompt,
                reasoning={"effort": "minimal"},
                # reasoning={"effort": "low"},
                text={"verbosity": "low"},
                max_output_tokens=32,
            )

            output = (resp.output_text or "").strip()

            # 结果有效
            if output in {"0", "1"}:
                return int(output), output

            # 结果无效 → 触发重试
            print(f"⚠️ Unexpected output (attempt {attempt}/{retries}): {repr(output)}")

        except openai.InternalServerError as e:
            print(f"⚠️ Server error (attempt {attempt}/{retries}): {e}")
        except Exception as e:
            print(f"⚠️ Other error (attempt {attempt}/{retries}): {e}")

        # 第3次失败后 sleep 一会
        if attempt == 3:
            print("⏸️ Sleeping before retry...")
            time.sleep(delay)

        # 达到最大次数 → 放弃
        if attempt == retries:
            print("❌ Failed after max retries")
            return -1, output if 'output' in locals() else ""



def build_prompt(title: str, summary: str, timeline_first: str) -> str:
    """构造 prompt"""
    report_text = summary if summary else f"{title}\n\n{timeline_first}"
    taxonomy = """
    ### Bug Bounty Report Taxonomy (for Invalid Reports)

    - **Technical Issues**  
      Issues involving technical problems that don't constitute security vulnerabilities, such as known bugs, unreproducible issues, or false positives.
      Positive Example (Invalid Report)
        1. 
        Full Path Disclosure in password lock
        supernatural submitted a report to Paragon Initiative Enterprises.\nFebruary 8, 2016, 7:09pm UTC\nHi,\nPassword input must be string but not checked in PasswordLock lib,\nIt will throw an exception on hash function call\nWarning: hash() expects parameter 2 to be string\nSo you must validate it in hashAndEncrypt and decryptAndVerify\nRegards
        Explanation:
        The parameter validation issue in the PasswordLock library was marked as Informative because the library was planned to be deprecated and replaced by Halite’s Password class.
        2.
        Potential IP revealing using UNC Path in Windows File Picker
        newfunction submitted a report to Tor.\nJuly 3, 2018, 12:09pm UTC\nThis report is inspired by #294364. The release note says that after fixing Bug 26424, UNC path is disabled in Tor. But I found that I can still type UNC path in Windows file picker dialog box, and that sends requests to remote servers without Tor proxy.\nSome social engineering is required to exploit this trick though. Attackers can use <input type=\"file\"> on their website, and trick users to click \"Browse\" and type an attacker-controlled IP address into file picker in UNC format.\nIs it possible to disable UNC path in the Windows file picker? If not, how about showing a warning message?\nImpact\nWith some social engineering, attackers can know user's real IP address with <input type=\"file\">.\n1 attachment\nF314980: UNC_Path_in_File_Picker.png
        Explanation:
        The issue is a known public bug and not a newly discovered security issue.
      Negative Example (Valid Report)
        1.
        Cross-site information assertion leak via Content Security Policy
        zemnmez submitted a report to Internet Bug Bounty.\nJune 18, 2014, 10:31pm UTC\nIt is possible to test for the satisfaction of certain assertions across origins by abuse of Content Security Policy. These could be assertions such as 'is the client logged into this website', or 'is the client logged in as this user', or 'does the client have access to these panels'. This general exploit affects a very large portion of non-static websites.\nContent Security Policy allows an endpoint to define certain controls on where specific kinds of content can be located, and most importantly allows the endpoint to define an endpoint where trespasses should be reported.\nHere is an example, to leak the result of the assertion 'is the user logged in as X' on Google Plus:\nHere is an example exploit flow to work out if the current user is 'Zemnmez', https://plus.google.com/106624718886599931522/.\nThe user is directed to an endpoint (ib) returning Content-Type text/html, an HTML image tag of src: https://plus.google.com/me/posts and a header:\nContent-Security-Policy:default-src *; img-src https://plus.google.com/me/posts https://plus.google.com/106624718886599931522/posts; report-uri ib\nIf the user is Zemnmez, the assertion does not fail and no report is generated since the image resolves to https://plus.google.com/106624718886599931522/posts which passes the Content Security Policy. If the user is not Zemnmez, the Content Security Policy sends a report back to the endpoint indicating that the policy was violated.\nThe report is sent back to 'ib' and looks like this:\nblocked-uri: \"https://plus.google.com\"\ndocument-uri: \"[...]\"\noriginal-policy: \"default-src *; img-src https://plus.google.com/me/posts https://plus.google.com/106624718886599931522/posts; report-uri ib\"\nreferrer: \"\"\nstatus-code: 200\nviolated-directive: \"img-src https://plus.google.com/me/posts https://plus.google.com/106624718886599931522/posts\"\nA similar exploit can be demonstrated for YouTube:\nYoutube exposes a video enhancement interface for videos at: https://www.youtube.com/enhance?feature=vm&v=[videoid]\nIf the current account accessing the video is not the owner of the video, they are directed to /oops.\nHere is a video owned by me:\nhttps://www.youtube.com/watch?v=G_bnKTH3Lts\nThe corresponding enhancement URL would be: https://www.youtube.com/enhance?feature=vm&v=G_bnKTH3Lts\nGiven the CSP header:\nContent-Security-Policy:default-src *; img-src https://www.youtube.com/enhance?feature=vm&v=G_bnKTH3Lts; report-uri ib\nIf the user is not logged in as me, this breaks the content security policy when \"https://www.youtube.com/enhance?feature=vm&v=G_bnKTH3Lts\" is embedded as an image, notifying the attacker that the assertion is false.\nAs another example, here is an exploit flow for the assertion 'is the user logged in on Google':\nWhen the user is not logged in, http://calendar.google.com redirects to http://accounts.google.com.\nAn attacker can load a webpage with a Content-Security-Policy header whitelisting calendar.google.com, google.com and www.google.com but not accounts.google.com, and specifying that incidents should be reported.\nBy embedding an image with the URL http://calendar.google.com, the attacker can detect if the user is logged into Google or not.\nThis can be exploited by an endpoint with the image and this header:\nContent-Security-Policy:default-src *; img-src calendar.google.com google.com www.google.com; report-uri ib\nWhere /ib is the relative URL of the endpoint. When not logged into Google, this request payload was sent to my server:\nblocked-uri: \"https://accounts.google.com\"\ndocument-uri: \"http://[...]/ib\"\noriginal-policy: \"default-src *; img-src calendar.google.com google.com www.google.com; report-uri ib\"\nreferrer: \"\"\nstatus-code: 200\nviolated-directive: \"img-src calendar.google.com google.com www.google.com\"\nThe general modus is to not whitelist an endpoint that may occur as the result of some action, and use the report feature to detect what path was taken by the action. To assert that a user has access to a control panel, a CSP can be set up that specifies only the control panel is an allowed image. For most control panels, inadequate privileges cause a Location header to be sent to a login page or other endpoint. This is detected and sent back to the server as a report.
        2.
        external entity expansion in Apache POI
        told_snider submitted a report to Internet Bug Bounty.\nAugust 21, 2014, 6:21pm UTC\nhi,\ni found and reported XXE in greenhouse.io and it turns out it is XXE in Apache POI :)\nthis vulnerability allows me to read system files and do other dangerous stuff.\nthey reported it to Apache POI and they fixed it:\nhttp://mail-archives.apache.org/mod_mbox/www-announce/201408.mbox/%3C003401cfbb3b%24a48ef2d0%24edacd870%24%40apache.org%3E\nthey told me it affects thousands of websites and services around the world and the advisory doesn't not include my name and can't be updated :(\nplease read my report:\nhttps://hackerone.com/reports/19958\nthanks\nbest regards",
    
    
    - **Third-party Related Issues**  
      Problems originating from external dependencies, open-source software, or third-party services where the organization has limited control.
      Positive Example (Invalid Report)
        1. 
        List of a ton of internal twitter servers available on GitHub
        a0005 submitted a report to X / xAI.\nMay 10, 2016, 4:25am UTC\nThe page at https://raw.githubusercontent.com/adi2909/basic-py/0532539f86cbb584aa7bfd8cc357fc9df4c25c03/data/allHostInfo.json\nhas a ton of internal info about twitter hosts, including MACs, NICs, other hardware info, and hostnames. This data, albeit a little dated, gives an attacker an excellent view into hardware, patching status, and network topology.\nI've uploaded a parsed JSON of this information\n1 attachment\nF92413: formatted.json
        Explanation:
        The Twitter-related information in the GitHub repositories mentioned in the report was deemed Informative, as X/xAI assessed it did not pose a significant security risk and no urgent fix was needed.
        2.
        Internal server error 500 at log.veris.in
        ak1t4 submitted a report to Veris.\nAugust 9, 2016, 9:38pm UTC\nINTRO:\ni have discovered an internal server error (500) at log.veris.in in sentry app & possible DoS injection with data garbage\nEXPLOITABILITY:\nSteps:\n1)After Sending this request Sentry is crash with an internal server error showing version of sentry and the capability of sending the issue with a form:\nhttps://log.veris.in/_static/31633a13250d151db904018a5b4bfc4d9954a727/sentry/dist\n2) The issue form permit send multiple reports without any validation and 200 code reply like this request:\n--\nPOST /api/embed/error-page/?eventId=40df85725d9745f4b01148e7deab5858&dsn=https%3A%2F%2Feb32d006141e48a8a439a2fe7fe50b43%40log.veris.in%2F1 HTTP/1.1\nHost: log.veris.in\nUser-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10.10; rv:45.0) Gecko/20100101 Firefox/45.0\nAccept: text/html,application/xhtml+xml,application/xml;q=0.9,/;q=0.8\nAccept-Language: es-ES,es;q=0.8,en-US;q=0.5,en;q=0.3\nAccept-Encoding: gzip, deflate, br\nContent-Type: application/x-www-form-urlencoded\nReferer: https://log.veris.in/_static/31633a13250d151db904018a5b4bfc4d9954a727/sentry/dist\nContent-Length: 48\nCookie: _ga=GA1.2.102943685.1470375862; utma=82828177.102943685.1470375862.1470375862.1470447007.2; utmz=82828177.1470375862.1.1.utmcsr=(direct)|utmccn=(direct)|utmcmd=(none); sentrysid=\"gAJ9cQEoWAoAAAB0ZXN0Y29va2llWAYAAAB3b3JrZWRxAlUFX25leHRYGQAAAC9hcGkvZW1iZWQvZXJyb3ItcGFnZS9pbi91Lg:1bWbwu:4ElVwbfFwj-m5qT7IQA5bqTFDNk\"; csrf=QtgwRAMxUpMON9GE4JWHuSRyONQBsIqs\nConnection: close\nname=test&email=test%40email.com&comments=test&=\nand response:\nHTTP/1.1 200 OK\nServer: nginx/1.4.6 (Ubuntu)\nDate: Tue, 09 Aug 2016 21:34:33 GMT\nContent-Type: application/json\nContent-Length: 0\nConnection: close\nAccess-Control-Allow-Headers: Content-Type, Authorization, X-Requested-With\nContent-Language: es\nAccess-Control-Max-Age: 1000\nVary: Accept-Language, Cookie\nAccess-Control-Allow-Origin:\nAccess-Control-Allow-Methods: GET, POST, OPTIONS\nStrict-Transport-Security: max-age=31536000\n--\n3) The POST method can change it for DELETE method, and the server responses with source code of sentry page form (see screenshots)\nIMPACT:\nAn attacker can use this information for information gathering and possible exploit of sentry app\nAn attacker can use the post form (without user validation or captcha or limit report) and send multiple reports with garbage data for possible DoS in server resources (cpu, me, disk, etc)\nFIX:\nChange permissions over sentry app log report and close for unauthorized access\nLet me know if more info needed\nBest Regards\n@ak1t4\n6 attachments\nF110903: Captura_de_pantalla_2016-08-09_a_las_18.15.29.png\nF110904: Captura_de_pantalla_2016-08-08_a_las_1.44.40.png\nF110905: Captura_de_pantalla_2016-08-08_a_las_1.44.26.png\nF110906: Captura_de_pantalla_2016-08-08_a_las_0.37.41.png\nF110907: Captura_de_pantalla_2016-08-09_a_las_18.19.51.png\nF110908: Captura_de_pantalla_2016-08-09_a_las_18.19.45.png
        Explanation:
        The issue was out of scope since it originated from Sentry (third-party software). No direct impact on Veris systems without a privilege escalation PoC.
      
      Negative Example (Valid Report)
        1.
        Internet-based attacker can run Flash apps in local sandboxes by using  special URL schemes (PSIRT-3299, CVE-2015-3079)
        jouko submitted a report to Internet Bug Bounty.\nJune 30, 2015, 2:33pm UTC\nSome of the sandbox logic of Flash Player can be circumvented on most web browsers by using special URL schemes. A website can deploy an SWF file via the data: or blob: URL schemes (perhaps others). An app started in this way runs in the \"local with files\" or \"local with networking\" sandbox, depending on the SWF attributes. This bug can be used in conjunction other attacks such as the Firefox-specific bug reported separately or MITM (CVE-2015-3044) to promote the local sandbox to \"local trusted\". This would allow unlimited cross-domain access.\nOn Chrome, the SWF can simply be encoded in a data: URL. This doesn't appear to work on other browsers (maybe there is a limit on the URL length or something else). On Firefox, Safari (recent versions, not version 5), and Chrome also allow loading the SWF from a blob: URL. On Firefox this apparently requires prefixing the URL with \"feed:\".\nThe vulnerability was patched in May 2015.
        2.
        change bank account numbers
        whit537 submitted a report to Gratipay.\nSeptember 28, 2015, 7:48pm UTC\nI leaked our bank account numbers for PNC and New Alliance in screenshots on https://github.com/gratipay/inside.gratipay.com/issues/308. They were up for about six days (and will have gone out in email to Gratipay contributors and watchers). I've removed the screenshots from the comments, but they're still up on the GitHub CDN.

    - **Scope/Policy Issues**  
      Reports that fall outside the defined boundaries of the bug bounty program's scope or violate program policies.
      Positive Example (Invalid Report)
        1. 
        Reward Money Leakage
        By monitoring the average bounty amounts of a team, you can infer a certain amount of information about the size of the bounties awarded, even if the team has chosen not to show bounty amounts. we have decided to close this report as Informative as we are okay with the current state of the bounty reward metrics and the information displayed. In coming to this decision, we looked at a few key factors:\nseverity\nsize of the affected area\npracticality of a fix\nSeverity\nThe severity of this information disclosure is extremely low in that only the first bounty amount would be revealed. It does not reveal the values of any subsequent bounties.\nSize of Affected Area\nAgain, the affected area is very small. More specifically, this information is revealed in the very specific case of a program that was previously private, that never offered bounties while in private, that later went public and switched to offering bounties.\nPracticality of a Fix\nFor us, this is the factor that ties it all together. While we could push out a fix that would fudge the numbers or wait to calculate the Average Bounty, there are many other ways this information could be obtained. A researcher could tweet or write an blog post about it. An enterprising hacker could scrape the site and reverse engineer the amounts based on the average that is displayed by utilizing any combination of other platform-wide numbers that are publicly available. Therefore we believe that this specific case can't be meaningfully mitigated by any single fix; in particular, clobbering the bounty metrics here limits one of the vectors, but still makes it easy to utilize any remaining ones.
        Explanation:
        The report was initially deemed a duplicate of #149437; after re-evaluation, HackerOne determined it did not constitute a vulnerability requiring a fix and only had reference value, so it was ultimately classified as Informative.
        2.
        .git file accessible on remote.bittorrent.com
        aslanemre submitted a report to BTFS.\nApril 10, 2020, 12:04pm UTC\nHi team,\ni detected your .git file accessible for any unauthorized user.\nurl : https://remote.bittorrent.com/static/webui/.git/config\nHTTP/1.1 200 OK\nSet-Cookie: BTURT=talon-i-0837bbfadd509c546-2; path=/; domain=.utorrent.com\nServer: TornadoServer/2.1.1git\nConnection: keep-alive\nContent-Length: 260\nLast-Modified: Wed, 18 Mar 2015 19:18:46 GMT\nAccept-Ranges: bytes\nContent-Type: text/html; charset=UTF-8\nCache-Control: public\nCache-Control: private\n[core]\nrepositoryformatversion = 0\nfilemode = true\nbare = false\nlogallrefupdates = true\n[remote \"origin\"]\nurl = git@github.com:bittorrent/webui.git\nfetch = +refs/heads/:refs/remotes/origin/\n[branch \"master\"]\nremote = origin\nmerge = refs/heads/master\nImpact\nchange perm for this
        Explanation:
        The reported bittorrent.com website is not within the scope of the BTFS bug bounty program.
      Negative Example (Valid Report)
        1.
        Blacklist bypass on Callback URLs
        agarri_fr submitted a report to Coinbase.\nMarch 22, 2015, 4:26pm UTC\nIn bug #47368, I was able to reach private IP addresses via the \"Test Now\" button of the \"Callback URL\" feature. Exploiting this flaw allowed me to reach the metadata server of your outbound proxy (which is, afaik, maintained by Proximo). A comment by aianus states that callbacks are now restricted \"from hitting any RFC 6890 IP addresses and networks\". This security measure can be bypassed used DNS rebinding.\nLet's consider what happens where an URL like http://test42.sqli.nicob.net/_hostmanager/healthcheck is submitted via the \"Merchants settings\":\n1) The hostname \"test42.sqli.nicob.net\" is resolved (twice) by your servers. Then the resulting IP address is checked against a blacklist. If the IP is blacklisted, the message \"Invalid callback URL\" is printed and processing stops\n2) If the IP isn't blacklisted, the request is sent to the outbound proxy managed by Proximo. The proxy will resolve \"test42.sqli.nicob.net\" too, without applying a strict blacklist. Then the target URL is accessed.\nIn order to exploit the flaw, we need a custom DNS server. A patched copy of dnschef can be used to send different answers at different times and bypass the filter. The following command will instruct the DNS server to answer with IP #2 twice (an authorized one), then IP #1 (a blacklisted one), then back to the beginning (scheme \"221\").\nCode 375 Bytes\nUnwrap lines Copy Download\n1 # ./rebind.py --ip1=127.0.0.1 --ip2=92.243.29.213 --scheme=221\n2[17:05:08] 54.144.123.243: cooking the response of type 'A' for test42.sqli.nicob.net to 92.243.29.213 [1]\n3[17:05:08] 54.82.64.0: cooking the response of type 'A' for test42.sqli.nicob.net to 92.243.29.213 [2]\n4[17:05:09] 54.162.118.12: cooking the response of type 'A' for test42.sqli.nicob.net to 127.0.0.1 [3]\nThe filters will see \"92.243.29.213\" and the proxy will see \"127.0.0.1\". And the Web interface will display the index page of the Web service listening on port TCP/80 of the loopback interface of the proxy server. Several ports were identified on loopback (80, 1080, 8000, 9177, ...) and I found some unprotected URL like http://127.0.0.1:80/_hostmanager/healthcheck (which simply displays \"OK\").\nRegarding exploitation:\nthe metadata server on 169.254.169.254 is unreachable (that's good for you!)\nthe pages found (:9177/status, :80/_hostmanager/healthcheck, :80/check, ...) are unproctected but not sensitive\nI may have missed some URL or web servers listening on loopback (brute-force is hard because of rate limitations)\nAdvice: the outbound proxy should implement a blacklist restricting access to internal and private IP addresses\nNB: this kind of DNS blacklist may be 1) used elsewhere by Coinbase2) exploited more easily in a different scenario
        2.
        Information disclosure (No rate limting in forgot password &amp; other login)
        protector47 submitted a report to Imgur.\nSeptember 30, 2015, 11:59pm UTC\nHi there,\nI noticed a small information leak which allows an attacker to check whether an email address is associated with an account.If your account is not associated with website then an error will become raise that \"That username or email was not found.\"\nYou should always return a status message like: \"If your email exists in our database, you'll receive a reset link\". That way an attacker cannot distinguish between the two cases.\nAlso you should add rate limiting :)\nThanks,
    

    - **Risk Assessment Category**  
      Issues that underwent security evaluation but were deemed to have minimal impact or below the risk threshold for action.
      Positive Example (Invalid Report)
        1. 
        stack trace exposed on  https://receipts.uber.com/
        going to https://receipts.uber.com/ will result in 404 not found html page but the response conatins some information disclosre on the machine
        Explanation:
        The report content was categorized as "Informative" and did not constitute an actual security vulnerability.
        2.
        Session Cookie Without Secure Flag,
        tangent90ninety submitted a report to Ed.\nApril 25, 2018, 3:54pm UTC\nAssigned to:-ED\nAssigned by:- Kirtikumar Anandrao Ramchandani\nAssigned on:- 25/04/2018\nBug overview:- Session Cookie without secure flag.\nCookie Name:- _gitlab_session\nDescription:-Risk description:\nSince the Secure flag is not set on the cookie, the browser will send it over an unencrypted channel (plain HTTP) if such a request is made. Thus, the risk exists that an attacker will intercept the clear-text communication between the browser and the server and he will steal the cookie of the user. If this is a session cookie, the attacker could gain unauthorized access to the victim's web session.\nRecommendation:I recommend reconfiguring the web server in order to set the flag(s) Secure to all sensitive cookies.\nReference:-https://blog.dareboost.com/en/2016/12/secure-cookies-secure-httponly-flags/.\nImpact\nThe secure flag is an option that can be set by the application server when sending a new cookie to the user within an HTTP Response. The purpose of the secure flag is to prevent cookies from being observed by unauthorized parties due to the transmission of a the cookie in clear text.\nTo accomplish this goal, browsers which support the secure flag will only send cookies with the secure flag when the request is going to a HTTPS page. Said in another way, the browser will not send a cookie with the secure flag set over an unencrypted HTTP request.\nBy setting the secure flag, the browser will prevent the transmission of a cookie over an unencrypted channel.
        Explanation:
        The exploitability of this issue is very low, and the program owner has no intention to fix it immediately.
      Negative Example (Valid Report)
        1.
        Flash Player information disclosure (etc.) CVE-2015-3044, PSIRT-3298
        jouko submitted a report to Internet Bug Bounty.\nMay 21, 2015, 7:39pm UTC\nThe vulnerability allows a malicious Flash app on a website to read and write Local Shared Objects belonging to any website. As a special case, LSO's of macromedia.com contain global Flash settings. Overwriting them allows e.g. unlimited access to camera and microphone of the target user. Other attacks are possible too, e.g. disclosure of sensitive information in LSO's (website-dependent) and triggering the double free bug in Flash Player Settings Manager reported separately.\nThe bug can be exploited with malformed jar: URLs on Firefox. Other browsers require other ways of spoofing the host, e.g. HTTP MITM or DNS spoofing.\nThe bug was patched in April 2015 and additional hardening in May 2015.
        2.
        View all deleted comments and rating of any app
        vijay_kumar submitted a report to Shopify.\nMay 2, 2016, 11:19am UTC\nHi ,\nDeleted comments and rating of any app can be viewed by following url -\nhttps://apps.shopify.com/<app>/reviews/<review-id>/edit\nfor example review with review id 47935 is deleted but still can be view by following link -\nhttps://apps.shopify.com/swell/reviews/47935/edit\nAs review id is incremental id so all reveiw of app can be collected easily.\nIt is not a big issue but deleted comment should not be allowed to view . Please let me know what you think about this .\nThanks
        
    - **Special Scenarios**  
      Unique cases involving joke content, debug modes, physical access requirements, or other unusual circumstances.
      Positive Example (Invalid Report)
        1. 
        Nextcloud update checks leaks information
        rtod submitted a report to Nextcloud.\nApril 23, 2021, 6:40pm UTC\nHi,\nI think this is more of a privacy concern than a security concern. However I wanted to check here first. Please direct me to an other suitable location if needed.\nIt is in relation to https://github.com/nextcloud/server/blob/master/lib/private/Updater/VersionCheck.php#L78\nThis is sending several things related to servers to Nextcloud. Especially the 'installedat' seems to have a very high likely hood to be unique for an instance. Allowing Nextcloud to track instances when doing the requests.\nI especially wonder why you chose this method here. Instead of the 'appstore' approach were you just have an big blob and have the server figure everything out.\nOther than that I could not find any mention about what data is send to Nextclouds servers and why. One could argue that pinging the updates.nextcloud.com has a legitimate reason. However I doubt that regarding the more track sensitive information. And even then it would be OK if you'd communicate about this clearly.\nAgain sorry if this is the wrong place. But I didn't wanna post this publicly if it is in any way sensitive.\nImpact\nThis could potentially cause legal issues if you are sending data that is not needed and identifiable.
        Explanation:
        The data (server installation timestamp) is used for staggered rollouts of new releases, is not considered personal data, and is not stored with IP addresses, thus it does not violate compliance rules.
        2.
        Exposed debug.log file leads to information disclosure
        muhammaddaffa submitted a report to MariaDB.\nJanuary 15, 2020, 12:44pm UTC\nAt the following address i have found debug.log file disclose the application full path on the server. And there is database username too in debug.log\nhttp://mariadb.org/wp-content/debug.log\nImpact\nInformation disclosure
        Explanation:
        The log file belonged to an older development version, not the production deployment, and has been removed.
      Negative Example (Valid Report)
        1.
        XXE in the Connector Designer
        A XML External Entity (XXE) vulnerability allowed an attacker to read arbitrary files on the server.
        2.
        Angular Expression Injection in the my.gmc.com Search Page
        My GMC website contained a parameter that allowed XSS injection. The vulnerable input parameter has been identified and remediated

    - **Path Disclosure Related**  
      Reports involving exposure of file paths, directory structures, or system paths that don't pose security risks. If the disclosed path includes sensitive or private directories (e.g., `/etc/`, `/home/`, `/private/`, `/internal/`, user-specific folders, or confidential project paths), classify it as **Valid (1)** because it exposes internal implementation details or unauthorized information. Only classify as **Invalid (0)** when the path is generic, public, or part of standard error messages without security impact.
      Positive Example (Invalid Report)
        1. 
        Full Path Disclosure In EasyDB
        supernatural submitted a report to Paragon Initiative Enterprises.\nFebruary 29, 2016, 5:26pm UTC\nHi,\nas reported in #115337\nabout a full path disclosure in EasyDB\nyou fixed some of them in last commits\nbut single function is vulnerable too and not fixed yet!\nif(count($params) != count($params,COUNT_RECURSIVE)){\nthrow new \\InvalidArgumentException(\"Invalid params\");\n}\nthis will check $params to be 1d array,\nadd this code before line 366 in EasyDB.php\nRegards\n1 attachment\nF75895: easydb.png
        Explanation:
        The remaining full path disclosure issue in EasyDB mentioned in the report was deemed Informative, as the staff planned to backport fixes from their personal fork later, and it was not recognized as an urgently addressable vulnerability.
        2.
        Ngnix Server version disclosure 404 Page!
        khizer47 submitted a report to Yelp.\nSeptember 9, 2016, 7:50am UTC\nHey,\nI have noticed that the 404 Not Found page of apiok.ru shows Ngnix server version!\nThis may b a Low Risk But If the attacker came to know about the Server version he can gather some public exploits of that server version & perform his malicious attacks.\nSimilar Report: #141125\nLink where the Server Version is been disclosed.\nhttps://engineeringblog.yelp.com/wp-content/\nScreen Shot Attached.\nThanks,\nKHIZER JAVED\n1 attachment\nF118549: Screenshot_from_2016-09-09_00-46-04.png",
        Explanation:
        version disclosure alone is not a security risk; no exploit path was provided.
      Negative Example (Valid Report)
        1.
        Full path disclosure on track.uber.com
        The page at track.uber.com had verbose stack traces enabled, allowing an attacker to learn information about the libraries, technologies and system information used in Uber Rush.
        2.
        Lack of rate limiting on get.uber.com leads to enumeration of promotion codes and estimation of a lower bound on the number of Uber drivers
        Through enumerating Uber invite codes one could come up with a lower bound on the number of Uber drivers. This was only a lower bound because some people changed their invite codes so enumerating the ~60 million default invite codes would not find theirs.

    - **Version Disclosure Related**  
      Issues revealing software version information that's considered non-sensitive or already publicly available.
      Positive Example (Invalid Report)
        1. 
        Potentially vulnerable version of Apache software in and default files on https://iandunn.name/
        ethnicalhacker submitted a report to Ian Dunn.\nAugust 19, 2016, 9:10pm UTC\nHi,\nThe underlying web server for https://iandunn.name/ is not configured to hide the version of Apache in place. As a result, when attempts are made for the following files, a verbose response is received revealing the underlying Apache version.\nIt should be noted that the underlying software could be back-ported and a newer version could be in place and should be investigated further. However, since the version reported is publicly known to contain vulnerabilities, a malicious attacker may be convinced to investigate further more malicious vulnerabilities.\nPotentially Vulnerable version of Apache in place:\nhttps://iandunn.name/wordpress/wp-admin.php\nhttps://iandunn.name/wordpress/wp-config.php\nAdditionally, the following default WordPress file was identified revealing the version of WordPress in place: and should be removed:\nhttps://iandunn.name/wordpress/readme.html\nThanks\n2 attachments\nF113429: vulnerable_apache_version.PNG\nF113430: default_wordpress_file.PNG
        Explanation:
        version disclosure was not considered a real vulnerability. Apache was maintained by Media Temple, a third-party host, and likely patched.
        2.
        Wordpress Version Disclosure Bug On Nextcloud
        cr4zyrud submitted a report to Nextcloud.\nDecember 4, 2016, 6:31am UTC\nHi @nextcloud ,\nDescription\nWordpress version disclosure.\nAffected items\nhttps://nextcloud.com/readme.html\nhttps://nextcloud.com/wp-admin/install.php\nhttps://nextcloud.com/wp-login.php\nThe impact of this vulnerability\nPossible Wordpress Version information disclosure.You are using wordpress 4.6.1 version also you not delete https://nextcloud.com/wp-admin/install.php if you got any type of database problem in your site attacker try to install it for deface,And to be noted that you not protect your admin panel https://nextcloud.com/wp-login.php with captcha attacker can easily Bruteforce your admin panel.\nWeb references\nhttp://www.hackingtutorials.org/web-application-hacking/hack-a-wordpress-website-with-wpscan/\nHow to fix this vulnerability\nJust Delete The readme.html from / root path\nand also delete install.php from /wp-admin/\nPlease resolved as close if not acceptable.Because this is my first hunting ;) .\nThanks
        Explanation:
        version disclosure and exposed files were not considered a security vulnerability; admin panel protected with strong credentials.
      Negative Example (Valid Report)
        1.
        Listing of email addresses of whitelisted business users visible at business.uber.com
        At business.uber.com a JSX file which has a listing of email addresses was accessible.
        2.
        Attacker can extract list of private project's project members
        jobert submitted a report to GitLab.\nApril 3, 2016, 9:15pm UTC\nThere's a minor information disclosure issue in the Import members feature. It can be abused to get a list of project members that are working on a private project. The following steps require that you're signed in as a user that can create a new project. When someone imports project members from another project, the following code is executed:\nCode 257 Bytes\nUnwrap lines Copy Download\n1# app/controllers/projects/project_members_controller.rb:96\n2def apply_import\n3  giver = Project.find(params[:source_project_id])\n4  \n5  # ...\n6\n7  redirect_to(namespace_project_project_members_path(project.namespace, project),\n8                notice: notice)\n9end\nWhen an attacker would specify a source_project_id that references a private project, it would copy the members of that project and it would add them to your own project. This way, you can check out who has access to which project. This information could be helpful in other attacks and/or could be used for social engineering since the email address of those people are public too.\nThe fix of this issue depends on if you want to allow projects to be imported the user has access to or only within the team scope.

    - **User/Data Exposure**  
      Cases where user information or general data was exposed but determined to be non-sensitive or intentionally public.
      Positive Example (Invalid Report)
        1. 
        User Enumeration and Information Disclosure
        pl_bounty submitted a report to Uber.\nJuly 31, 2016, 10:57am UTC\nVulnerability Name: User Enumeration and Information Disclosure\nDescription:\nIt was possible to enumerate users for SquareSpace admin console in uber-movement.\nPlease find below details of users enumerated:\nadmin@gmail.com\njason@jasonbarone.com Information Disclosure in https://uber-movement.squarespace.com/?format=json helped me enumerate user for https://uber-movement.squarespace.com/config\nPlease find attach document for proof of concept.\n1 attachment\nF108706: UserEnumeration.docx
        Explanation:
        Marked Informative — the SquareSpace login page was out of scope, and the JSON data disclosed was not considered sensitive.
        2.
        Wordpress Users Disclosure (/wp-json/wp/v2/users/) on data.gov
        nagli submitted a report to GSA Bounty.\nJuly 25, 2020, 3:48pm UTC\nSummary:\nHello TTS Bug bounty team!\nI have found data.gov User/admin usernames disclosed.\nUsing REST API, we can see all the WordPress users/author with some of their information.\nSteps To Reproduce:\nYou can find the information disclosure by going to (data.gov/wp-json/wp/v2/users/)\nSupporting Video:\n\nVideo F922807: data.gov.mov 40.49 MiB\nZoom in Zoom out Copy Download\nResponse:\nCode 175 Bytes\nUnwrap lines Copy Download\n1[{\"id\":600633,\"name\":\"Aaron Borden\",\"url\":\"\",\"description\":\"\",\"link\":\"https:\\/\\/www.data.gov\\/author\\/aaron-bordengsa-gov\\/\",\"slug\":\"aaron-bordengsa-gov\",\"avatar_urls\":etc....\nFix:\nUse this code will hide the users list and give 404 as the result, while rest of the api calls keep running as they were.\nCode 308 Bytes\nUnwrap lines Copy Download\n1add_filter( 'rest_endpoints', function( $endpoints ){\n2    if ( isset( $endpoints['/wp/v2/users'] ) ) {\n3        unset( $endpoints['/wp/v2/users'] );\n4    }\n5    if ( isset( $endpoints['/wp/v2/users/(?P<id>[\\d]+)'] ) ) {\n6        unset( $endpoints['/wp/v2/users/(?P<id>[\\d]+)'] );\n7    }\n8    return $endpoints;\n9});\nSimilar reports:\n(https://hackerone.com/reports/356047)\n(https://hackerone.com/reports/370777)\n(https://hackerone.com/reports/772744)\nThank you very much.\nImpact\nMalicious counterpart could collect the usernames disclosed (and the admin user) and be focused throughout BF attack (as the usernames are now known), making it less harder to penetrate the data.gov systems.\n1 attachment\nF922807: data.gov.mov
        Explanation:
        WordPress author usernames are public by default and are not considered sensitive information.
      Negative Example (Valid Report)
        1.
        Requested and received edit access to Google form
        Per the policies laid out in www.hackerone.com/uber social engineering attempts are explicitly out of scope:\nSocial engineering attempts (this includes phishing attacks against Uber employees)\nFailure to follow these policies will result in forfeiture of any bounty and a potential ban from the program. In this case, we opted not to ban the reporter at our discretion for his past contributions.
        2.
        GFM renderer leaks external issue tracker URL of private project
        jobert submitted a report to GitLab.\nApril 22, 2016, 5:34am UTC\nVulnerability details\nThe GFM renderer has the ability to cross-link issues between projects. When this project is private and the user doesn't have access, the link isn't made. This is good. However, when the private project has an external issue tracker set up, an attacker can extract the external URL from a private project. In some cases, this could lead to the disclosure of the issue.\nProof of concept\nAs a victim, set up a new private project and activate an external issue tracker. I used Jira to reproduce my find. Lets say the victim's project can be found at root/secret. Now sign in as a different user that does not have access to that program. Create a new project. In that project, create an issue with the body root/secret#1. The rendered body of the issue will now contain a link to the issue URL of the private project.\nGuessing namespaces\nThe issue described above is hard to exploit because there are two unknowns to the attacker: the namespace and the name of the private project. I find an ID enumeration vulnerability in the merge request controller that allows an attacker to dump all namespaces and project names. An attacker can use this endpoint to generate a markdown message that contains all namespaces and project names, appended with #1 in order to extract all external issue tracker URLs.\nThe ID enumeration vulnerability can be reproduced by creating a new merge request and changing the merge_request[target_project_id] parameter in the URL to reference another project. The returned HTML will contain the name of the namespace and project name of the project associated with that ID. By enumerating all IDs, all project names can be extracted.\nhttp://gitlab-instance/jane/project/merge_requests/new?change_branches=true&merge_request%5Bsource_branch%5D=fix&merge_request%5Bsource_project_id%5D=20&merge_request%5Btarget_branch%5D=master&merge_request%5Btarget_project_id%5D=24\nThe name of the project can be found in the response on line 74 and 75:\nImage F88690: Screen_Shot_2016-04-21_at_22.30.18.png 54.36 KiB\nZoom in Zoom out Copy Download\nImpact\nThe issue by itself isn't super likely to be exploited, because the attacker doesn't know the namespace and project name. However, by combing the two issues, they become a lot more severe. Both issues should be addressed in order to mitigate the leakage of the private program names and the external issue tracker URL of a private project.\n1 attachment\nF88690: Screen_Shot_2016-04-21_at_22.30.18.png
        

    - **File/Directory Related**  
      The sensitive paths were properly access-restricted or are public files that don't contain sensitive information.
      Positive Example (Invalid Report)
        1. 
        Visibility  Robots.txt file
        akshay_raj submitted a report to Eternal.\nAugust 2, 2016, 10:35pm UTC\nIssue detail:-\nThe web server contains a robots.txt file.\nIssue background:-\nThe file robots.txt is used to give instructions to web robots, such as search engine crawlers, about locations within the web site that robots are allowed, or not allowed, to crawl and index.\nThe presence of the robots.txt does not in itself present any kind of security vulnerability. However, it is often used to identify restricted or private areas of a site's contents. The information in the file may therefore help an attacker to map out the site's contents, especially if some of the locations identified are not linked from elsewhere in the site. If the application relies on robots.txt to protect access to these areas, and does not enforce proper access control over them, then this presents a serious vulnerability.\nIssue remediation:-\nThe robots.txt file is not itself a security threat, and its correct use can represent good practice for non-security reasons. You should not assume that all web robots will honor the file's instructions. Rather, assume that attackers will pay close attention to any locations identified in the file. Do not rely on robots.txt to provide any kind of protection over unauthorized access.\nURL:- https://www.zomato.com/robots.txt\nUser-agent: Googlebot\nDisallow: /admin/\nDisallow: /clients/\nDisallow: /acd/\nDisallow: /voicephp/\nDisallow: /downloads/\nDisallow: /nonsvn/\nDisallow: /zast\nAllow: /\nIf u have robots.txt file so attacker can see all Your secret pages!\nlike www.example.com/admin....\nSitemap:- https://www.zomato.com/sitemap_seznam.xml.gz\n1 attachment\nF109227: z.png
        Explanation:
        Marked Informative — robots.txt is not a vulnerability by itself. The sensitive paths listed were properly access-restricted, so no security issue.
        2.
        Directory Listing on https://promo-services-staging.brave.com
        testingforbugs submitted a report to Brave Software.\nJune 26, 2018, 6:23pm UTC\nSummary:\nHi Brave team,\nHope you are good I have found a directory listing vulnerability at https://promo-services-staging.brave.com\nProducts affected:\nBrave website page.\nSteps To Reproduce:\nGo to https://promo-services-staging.brave.com/swaggerui/\nSupporting Material/References:\nReference: This is similar to https://hackerone.com/reports/175320\nSee Attached Screenshot\nI hope you will fix this as soon as possible.\nBest Regards\nAman Mahendra\nImpact\nInformation Disclosure Using Directory Listing.\n1 attachment\nF312676: Brave_Directory_Listing.jpg",
   
        Explanation:
        The directory listing is an intended public behavior for Swagger API documentation and does not expose any sensitive information
      Negative Example (Valid Report)
        1.
        SSRF when importing a project from a git repo by URL
        Fixed in 8.17.4, 8.16.8, and 8.15.8\nSSRF when importing a project from a Repo by URL\nGitLab instances that have enabled project imports using \"Repo by URL\" were vulnerable to Server-Side Request Forgery attacks. By specifying a project import URL of localhost an attacker could target services that are bound to the local interface of the server. These services often do not require authentication. Depending on the service an attacker might be able craft an attack using the project import request URL.\nThis update blocks all import attempts from localhost and all bound server interfaces other than those assigned as GitLab web or SSH services (Typically ports 22 and 443). This update also blocks all import attempts from TCP ports below 1024 with the exception of ports 22, 80 and 443. 17286\nThanks to Strukt via HackerOne for reporting this vulnerability.
        2.
        User credentials leak and arbitrary local file read/leak due to same-origin-policy violation
        bjornruytenberg submitted a report to Internet Bug Bounty.\nMay 5, 2016, 12:20pm UTC\nVulnerability details\nA vulnerability exists in Flash Player that allows violating the same-origin-policy. An attacker can read sensitive local files and communicate with remote servers. As a result, this allows uploading the content of these local files to an attacker-controlled remote server. In addition, this vulnerability enables an attacker to obtain a user's Windows logon credentials.\nOn February 15, I submitted this vulnerability to Mozilla and Adobe.\nOn February 16, this vulnerability was confirmed by Jeromie Clark of Adobe.\nOn April 26, I received an update from Adobe PSIRT. To mitigate the vulnerability, Adobe will introduce a new feature in Flash Player that will further restrict local filesystem access. This feature will be enabled by default. Adobe expects this feature will be available in Flash Player in Fall 2016.\nI understand it is customary issues are resolved and publicly acknowledged before submission to ibb-flash. However, as indicated above, a solution is not expected to arrive before Fall 2016. Considering this is a long time from now, I would like to ask whether my report can be considered for a bug bounty at this time.\nShould you decide to take my report into consideration at this time, I can provide a full advisory, including working PoCs for every affected host environment.\nCase IDs\nAdobe: PSIRT-5019\nMozilla BMO: 1248487 / ADBE 4118316\nReferences at Adobe familiar with this case:\nJeromie Clark, jeclark@adobe.com\nPeleus Uhley, puhley@adobe.com\nAffected host browsers\nAll current versions of:\nFirefox\nChrome\nInternet Explorer (8 and up)\nEdge\nMicrosoft Office 2010, 2013 and 2016\nTested with\nFlash Player 20.0.0.306 and up\nWindows XP, Windows 7, Windows 8.1, and Windows 10. All Windows and IE/Edge updates available to date were applied.
    

    - **Configuration/Credentials Related**  
      Issues involving configuration files, test credentials, or placeholder keys that have no security impact.
      Positive Example (Invalid Report)
        1. 
        Public and secret api key leaked via omise github repo(owned by omise)
        noobwalid submitted a report to Omise.\nMarch 11, 2019, 6:10pm UTC\nFound secret key of particular omise accounts!\nFunctionality of the public and secret keys are described below:\nPublic key\nThe public key can be used to create tokens via javascript from your customers browsers. This key can be safely exposed to the outside world.\nSecret key\nThe secret key can be used to create customers, cards and charges and to retrieve information about your account, such as its balance. You must keep this key from prying eyes.\nI have got both public and secret key on omise github repo.But not sure if they were created only for testing purpose\nGo to :\nhttps://github.com/omise/omise-php/blob/1158aeceb83c55d4b2188b75ae0f899d7af3881a/README.md\nscroll down.and you will see leaked keys!!\nCode 226 Bytes\nUnwrap lines Copy Download\n1<?php\n2require_once dirname(__FILE__).'/vendor/autoload.php';\n3\n4define('OMISE_PUBLIC_KEY', 'pkey_test_54ot96fkr3i2op60cng');\n5define('OMISE_SECRET_KEY', 'skey_test_54ot96fkr3i2op60cng');\n6define('OMISE_API_VERSION', '2017-11-02');\nthank you\nImpact\nAttacker can use the secret key to create customers,cards and charges and to retrieve info about the particular account,such as its balance.
        Explanation:
        The reported keys are invalid placeholders used as examples in the GitHub code repository and are not actual valid keys.
        2.
        JDBC credentials leaked via github
        walidhossain010 submitted a report to Yelp.\nJuly 22, 2020, 11:21pm UTC\nSummary:\njdbc credentials found on a public github repo.though the repo belongs to yelp or not there is a doubt.I have found many more sensitive data on that repo.so kindly check the repo all together.sensitive data found publicly.\n## Platform(s) Affected:\nwebsite\n## Steps To Reproduce:\nvisit the link\nyou will see leaked credentials.also visit other path to discover more sensitive info.\nImpact\nprivate credentials disclosure.\n1 attachment\nF917871: Screenshot_2020-07-23_at_5.17.27_AM.png
        Explanation:
        The credentials in this GitHub repository do not belong to any Yelp services or users.
      Negative Example (Valid Report)
        1.
        [sms-be-vip.twitter.com] vulnerable to Jetleak
        molejarka submitted a report to X / xAI.\nJune 9, 2016, 6:41pm UTC\nVersion of Jetty installed on sms-be-vip.twitter.com (9.2.6.v20141205) is vulnerable to Jetleak.\nJetleak allows to read arbitrary data from previous requests submitted to the server by other users.\nMore information about Jetleak here:\nhttps://blog.gdssecurity.com/labs/2015/2/25/jetleak-vulnerability-remote-leakage-of-shared-buffers-in-je.html\nTool to check Jeleak:\nhttps://github.com/GDSSecurity/Jetleak-Testing-Script\nBelow sample HTTP request and response:\nGET / HTTP/1.1\nHost: sms-be-vip.twitter.com\nUser-Agent: Mozilla/5.0 (Windows NT 6.1; rv:46.0) Gecko/20100101 Firefox/46.0\nAccept: text/html,application/xhtml+xml,application/xml;q=0.9,/;q=0.8\nAccept-Language: en-US,en;q=0.5\nAccept-Encoding: gzip, deflate, br\nDNT: 1\nConnection: close\nHTTP/1.1 200 OK\nDate: Thu, 09 Jun 2016 18:31:04 GMT\nContent-Type: text/html; charset=ISO-8859-1\nConnection: close\nServer: Jetty(9.2.6.v20141205)\nCode 613 Bytes\nUnwrap lines Copy Download\n1<html>\n2 <head>\n3  <title>Stratus.025: Welcome</title>\n4  <style type=\"text/css\">\n5   h1, p, table, a, body { font-family: Helvetica,Verdana,Arial; font-size: 11px; }\n6   h1 { font-size: 13px; font-weight: bold; }\n7   table { border: solid 1px #999999; border-collapse:collapse; empty-cells: show; padding:2px; }\n8   th { font-weight: bold; background-color:#666666; color:#FFFFFF; text-align: left; }\n9   th, td  { border-collapse:collapse; border: solid 1px #999999; }\n10   tr.queue  { background-color:#F5F5F5; }\n11   tr.warn  { background-color:#FF9090; }\n12  </style>\n13 </head>\n14 <body>\n15<h1>Stratus.025</h1>\n16 </body>\n17</html>
        2.
        Information Disclosure
        mugeesahmed submitted a report to drchrono.\nJune 4, 2016, 2pm UTC\nHey,\nI found Following Security issue on your site.\nInformation Disclosure :-\nyour Wordpress installation in Disclosing its version Number in https://drchrono.com/blog/readme.html\nThis can a hacker in speeding up the process or information gathering though discovering your wordpress version number a attacker could use specific exploits made just for your version.\nMissing Best Practice :-\nThere are Two outdated plugins in your Wordpress site\nWordpress-importer\nWufoo-shortcode\nThis could Serve as a Potential Thread to your site because outdated plugins are often Vulnerable to attacks\nand could also be vulnerable to 0days\nThe Website Plugins Should be update regularly to prevent your site from getting attacked.\nProve of Concept :-\nhttps://drchrono.com/blog/wp-content/plugins/wufoo-shortcode/readme.txt\nhttps://drchrono.com/blog/wp-content/plugins/wordpress-importer/readme.txt\n1 attachment\nF97819: readme.png",
    

    - **System Function Design**  
      Behaviors that are intentionally built into the system's core functionality and work as designed.
      Positive Example (Invalid Report)
        1. 
        The \"Download Raw Diff\" URL is viewable by everyone
        newfunction submitted a report to Phabricator.\nMay 23, 2018, 4:16pm UTC\nmongoose\nThis is similar to #213942, but less severe. Here is what you said in #213942:\nThe change makes us write files with narrow permissions (instead of broad permissions), write temporary files (instead of permanent files) and [...]\nIf I understand your comment correctly, suppose that an Administrator creates a diff and revision and sets its visibility to \"Administrators\", it means that non-admin users cannot view the raw diff via a URL generated by Phabricator, even if the URL is generated randomly, is it correct?\nBut here is what I find with repro steps:\nLog in an Phabricator account. Then go to http://phab.local/differential/diff/create\nEnter any raw diff. Change the \"Visible to\" to \"Administrators\". Click \"Create Diff\".\nLeave \"Attach To\" as \"Create a new Revision...\". Click \"Continue\".\nIn the \"Create Revision\" page, change the \"Visible to\" to \"Administrators\" and \"Editable By\" to \"Administrators\". Click \"Create New Revision\".\nIn the \"Differential\" page, click \"Download Raw Diff\" on the right. After the page is fully loaded, copy the URL.\nOpen a new Private browser window (so that you are logged off). Visit the copied URL. You can see the raw diff, even if you are not logged in any account.\nAlthough you are using a temporary files for the raw diff file, it's clear that there's no permission set to this file, because anyone with the URL can view it.\nImpact\nI can think of two attack scenarios:\nLet's say that every developer in my team is in the same discussion group. I post a Raw Diff URL to the group. I think I am safe to do so because Phabricator should block non-admin from viewing it. But in reality, everyone, including less trusted members, has access to the restricted raw diff file. Note that there's no warning telling me not to share the URL.\nSuppose there's a directory listing vulnerability on my server, an attacker can use that vulnerability together with this issue to read all raw diff files in the temp folders.\nmongoose\nSincerely,\nXiaoyin\n1 attachment\nF300774: raw_diff_accessible_to_everyone.jpg
        Explanation:
        The behavior is the system's expected design, and related discussions have been recorded in the public issue tracker.
        2.
        Username Enumeration
        ahpaleus submitted a report to Nextcloud.\nAugust 5, 2019, 1:42pm UTC\nHi, it is possible to determine the existence of a user account. It reveals username which can open new attack vectors.\nVersion: Nextcloud 16.0.3\nRequest for existing account:\nCode 265 Bytes\nUnwrap lines Copy Download\n1GET /avatar/admin/80?v=-472 HTTP/1.1\n2Host: localhost:8084\n3User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10.14; rv:68.0) Gecko/20100101 Firefox/68.0\n4Accept: image/webp,*/*\n5Accept-Language: pl,en-US;q=0.7,en;q=0.3\n6Accept-Encoding: gzip, deflate\n7Connection: close\nResponse:\nCode 1.47 KiB\nUnwrap lines Copy Download\n1HTTP/1.1 201 Created\n2Date: Mon, 05 Aug 2019 12:43:11 GMT\n3Server: Apache/2.4.25 (Debian)\n4X-Powered-By: PHP/7.3.7\n5Set-Cookie: oce1t377r5iz=b19f9e53305ed1b27e1cf8e3a247208c; path=/; HttpOnly\n6Expires: Mon, 05 Aug 2019 13:13:11 +0000\n7Cache-Control: max-age=1800, must-revalidate\n8Pragma: public\n9Set-Cookie: oc_sessionPassphrase=TBaKNScbSUHcFfqtUUSk9opsYsCC5CjhTXspeP35sujzHmmyVisl7GQpQ6Yngg%2FwEUrD3aLUwgxdKqn9sUnwVRXtXwE9QsYom3iCnncIHDpRSOELfutM%2FhobasmvfxpJ; path=/; HttpOnly\n10Content-Security-Policy: default-src 'none';base-uri 'none';manifest-src 'self';script-src 'nonce-Q3FHKzg2MytoV0pEZnZ0VVBidUplSW53RG1ISXpIUmQvNW82ZnhBN1Izdz06YmU3d3c4R3d5UlVxVVpNblIvYkFOZWZEUVFyeHFqZ01wZmxSQno5Q0tCQT0=';style-src 'self' 'unsafe-inline';img-src 'self' data: blob:;font-src 'self' data:;connect-src 'self';media-src 'self';frame-ancestors 'self';worker-src 'self' blob:\n11X-Frame-Options: SAMEORIGIN\n12X-XSS-Protection: 1; mode=block\n13X-Content-Type-Options: nosniff\n14X-Robots-Tag: none\n15X-Download-Options: noopen\n16X-Permitted-Cross-Domain-Policies: none\n17Referrer-Policy: no-referrer\n18Set-Cookie: nc_sameSiteCookielax=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=lax\n19Set-Cookie: nc_sameSiteCookiestrict=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=strict\n20Last-Modified: Mon, 05 Aug 2019 12:42:57 +0000\n21ETag: \"a684d35e3573baabbab61c6decb7ca27\"\n22Content-Disposition: inline; filename=\"avatar.80.png\"\n23Content-Length: 1036\n24Connection: close\n25Content-Type: image/png\n26\n27PNG\n28(...)\nRequest for non-existent account:\nCode 266 Bytes\nUnwrap lines Copy Download\n1GET /avatar/admin1/80?v=-472 HTTP/1.1\n2Host: localhost:8084\n3User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10.14; rv:68.0) Gecko/20100101 Firefox/68.0\n4Accept: image/webp,*/*\n5Accept-Language: pl,en-US;q=0.7,en;q=0.3\n6Accept-Encoding: gzip, deflate\n7Connection: close\nResponse:\nCode 1.34 KiB\nUnwrap lines Copy Download\n1HTTP/1.1 404 Not Found\n2Date: Mon, 05 Aug 2019 13:29:45 GMT\n3Server: Apache/2.4.25 (Debian)\n4X-Powered-By: PHP/7.3.7\n5Set-Cookie: oce1t377r5iz=cda3160542ce283068e73ed16542d5ab; path=/; HttpOnly\n6Expires: Thu, 19 Nov 1981 08:52:00 GMT\n7Cache-Control: no-cache, no-store, must-revalidate\n8Pragma: no-cache\n9Set-Cookie: oc_sessionPassphrase=DI98NE8f%2BG9wkqaUyWpumnB8VYIWb%2BD2qFyDIOz0xiBvryxhwcI6IEmHFDLCpdOYbOZWLuHu5tnYzPGi1I6XS8%2FJv2dyJTanfFrWouSlMGZKpex8gy78Hgg7r%2B02ZDHi; path=/; HttpOnly\n10Content-Security-Policy: default-src 'none';base-uri 'none';manifest-src 'self';script-src 'nonce-cXJJUWhCc25YRHBXV3ZHTThkMVFVZU5IMVdXd2NVbVM0cE1ucXlWUHpCcz06MFBwSzgxSmhEVnRrYlpubXNLUUVLSUVNNVZmVVAzL2RzdndUM1VFN2kzST0=';style-src 'self' 'unsafe-inline';img-src 'self' data: blob:;font-src 'self' data:;connect-src 'self';media-src 'self';frame-ancestors 'self';worker-src 'self' blob:\n11X-Frame-Options: SAMEORIGIN\n12X-XSS-Protection: 1; mode=block\n13X-Content-Type-Options: nosniff\n14X-Robots-Tag: none\n15X-Download-Options: noopen\n16X-Permitted-Cross-Domain-Policies: none\n17Referrer-Policy: no-referrer\n18Set-Cookie: nc_sameSiteCookielax=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=lax\n19Set-Cookie: nc_sameSiteCookiestrict=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=strict\n20Content-Length: 0\n21Connection: close\n22Content-Type: text/html; charset=UTF-8\nImpact\nInformation disclosure which opens new attack vectors - helpful for injections/brute-force attacks/social-engineering etc.
        Explanation:
        According to Nextcloud's threat model, user enumeration is considered an acceptable risk at this time.
      Negative Example (Valid Report)
        1.
        Application error message
        dr_dragon submitted a report to Coinbase.\nJune 27, 2016, 2:12am UTC\npoc url:https://developers.coinbase.com/api/%e3h\nThis page contains an error/warning message that may disclose sensitive information.The message can also contain the location of the file that produced the unhandled exception.This may be a false positive if the error message is found in documentation pages.\n1 attachment\nF101869: 1.PNG
        2.
        Know undisclosed Bounty Amount when Bounty Statistics are enabled
        vijay_kumar submitted a report to HackerOne.\nJune 28, 2016, 6:53pm UTC\nHi,\nWhen a program does not disclose How much bounty is paid to particular report , but if bounty statics is enabled then undisclosed Bounty Amount can be enumerated.\nFor example Uber does not disclose bounty awarded to particular researcher but show bounty statics so we can write a script that check in every 5 or 10 sec bounty statics and if new Total bounty paid amount is found then it save it in text file . So we can get bounty awarded to a particular report by -\n\"New Total bounty paid Amount - Old Total Bounty Paid Amount\" .\nBy using this i can comment about recently bounty paid by uber-\nfin1te = 3000$\nishwar_prasad_bhat = 500$\ntahamah = 500$\naabuagla = 2000$\nsafedog = 5000$\nbrakhane = 10000$\nbenhayak = 3000$\nnismo = 250$\njouko = 5100$\nganapa = 500$\nI also write a php script which check in every 10 sec , and if new record is bound then save it in txt file. Further by comparing i can comment Who got how much Bounty.\nPossible Fix : Update bounty statics after 24 hrs OR after 5 bounties are paid.\nThanks\n1 attachment\nF102303: poc.rar

    - **Security Trade-off Design**  
      Deliberate design choices where security risks are accepted to maintain usability or other business priorities.
      Positive Example (Invalid Report)
        1. 
        Username Enumeration
        ahpaleus submitted a report to Nextcloud.\nAugust 5, 2019, 1:42pm UTC\nHi, it is possible to determine the existence of a user account. It reveals username which can open new attack vectors.\nVersion: Nextcloud 16.0.3\nRequest for existing account:\nCode 265 Bytes\nUnwrap lines Copy Download\n1GET /avatar/admin/80?v=-472 HTTP/1.1\n2Host: localhost:8084\n3User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10.14; rv:68.0) Gecko/20100101 Firefox/68.0\n4Accept: image/webp,*/*\n5Accept-Language: pl,en-US;q=0.7,en;q=0.3\n6Accept-Encoding: gzip, deflate\n7Connection: close\nResponse:\nCode 1.47 KiB\nUnwrap lines Copy Download\n1HTTP/1.1 201 Created\n2Date: Mon, 05 Aug 2019 12:43:11 GMT\n3Server: Apache/2.4.25 (Debian)\n4X-Powered-By: PHP/7.3.7\n5Set-Cookie: oce1t377r5iz=b19f9e53305ed1b27e1cf8e3a247208c; path=/; HttpOnly\n6Expires: Mon, 05 Aug 2019 13:13:11 +0000\n7Cache-Control: max-age=1800, must-revalidate\n8Pragma: public\n9Set-Cookie: oc_sessionPassphrase=TBaKNScbSUHcFfqtUUSk9opsYsCC5CjhTXspeP35sujzHmmyVisl7GQpQ6Yngg%2FwEUrD3aLUwgxdKqn9sUnwVRXtXwE9QsYom3iCnncIHDpRSOELfutM%2FhobasmvfxpJ; path=/; HttpOnly\n10Content-Security-Policy: default-src 'none';base-uri 'none';manifest-src 'self';script-src 'nonce-Q3FHKzg2MytoV0pEZnZ0VVBidUplSW53RG1ISXpIUmQvNW82ZnhBN1Izdz06YmU3d3c4R3d5UlVxVVpNblIvYkFOZWZEUVFyeHFqZ01wZmxSQno5Q0tCQT0=';style-src 'self' 'unsafe-inline';img-src 'self' data: blob:;font-src 'self' data:;connect-src 'self';media-src 'self';frame-ancestors 'self';worker-src 'self' blob:\n11X-Frame-Options: SAMEORIGIN\n12X-XSS-Protection: 1; mode=block\n13X-Content-Type-Options: nosniff\n14X-Robots-Tag: none\n15X-Download-Options: noopen\n16X-Permitted-Cross-Domain-Policies: none\n17Referrer-Policy: no-referrer\n18Set-Cookie: nc_sameSiteCookielax=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=lax\n19Set-Cookie: nc_sameSiteCookiestrict=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=strict\n20Last-Modified: Mon, 05 Aug 2019 12:42:57 +0000\n21ETag: \"a684d35e3573baabbab61c6decb7ca27\"\n22Content-Disposition: inline; filename=\"avatar.80.png\"\n23Content-Length: 1036\n24Connection: close\n25Content-Type: image/png\n26\n27PNG\n28(...)\nRequest for non-existent account:\nCode 266 Bytes\nUnwrap lines Copy Download\n1GET /avatar/admin1/80?v=-472 HTTP/1.1\n2Host: localhost:8084\n3User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10.14; rv:68.0) Gecko/20100101 Firefox/68.0\n4Accept: image/webp,*/*\n5Accept-Language: pl,en-US;q=0.7,en;q=0.3\n6Accept-Encoding: gzip, deflate\n7Connection: close\nResponse:\nCode 1.34 KiB\nUnwrap lines Copy Download\n1HTTP/1.1 404 Not Found\n2Date: Mon, 05 Aug 2019 13:29:45 GMT\n3Server: Apache/2.4.25 (Debian)\n4X-Powered-By: PHP/7.3.7\n5Set-Cookie: oce1t377r5iz=cda3160542ce283068e73ed16542d5ab; path=/; HttpOnly\n6Expires: Thu, 19 Nov 1981 08:52:00 GMT\n7Cache-Control: no-cache, no-store, must-revalidate\n8Pragma: no-cache\n9Set-Cookie: oc_sessionPassphrase=DI98NE8f%2BG9wkqaUyWpumnB8VYIWb%2BD2qFyDIOz0xiBvryxhwcI6IEmHFDLCpdOYbOZWLuHu5tnYzPGi1I6XS8%2FJv2dyJTanfFrWouSlMGZKpex8gy78Hgg7r%2B02ZDHi; path=/; HttpOnly\n10Content-Security-Policy: default-src 'none';base-uri 'none';manifest-src 'self';script-src 'nonce-cXJJUWhCc25YRHBXV3ZHTThkMVFVZU5IMVdXd2NVbVM0cE1ucXlWUHpCcz06MFBwSzgxSmhEVnRrYlpubXNLUUVLSUVNNVZmVVAzL2RzdndUM1VFN2kzST0=';style-src 'self' 'unsafe-inline';img-src 'self' data: blob:;font-src 'self' data:;connect-src 'self';media-src 'self';frame-ancestors 'self';worker-src 'self' blob:\n11X-Frame-Options: SAMEORIGIN\n12X-XSS-Protection: 1; mode=block\n13X-Content-Type-Options: nosniff\n14X-Robots-Tag: none\n15X-Download-Options: noopen\n16X-Permitted-Cross-Domain-Policies: none\n17Referrer-Policy: no-referrer\n18Set-Cookie: nc_sameSiteCookielax=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=lax\n19Set-Cookie: nc_sameSiteCookiestrict=true; path=/; httponly;expires=Fri, 31-Dec-2100 23:59:59 GMT; SameSite=strict\n20Content-Length: 0\n21Connection: close\n22Content-Type: text/html; charset=UTF-8\nImpact\nInformation disclosure which opens new attack vectors - helpful for injections/brute-force attacks/social-engineering etc.
        Explanation:
        According to Nextcloud's threat model, user enumeration is considered an acceptable risk at this time.
        2.
        Information disclosure of website
        1_1_1 submitted a report to Brave Software.\nOctober 31, 2016, 3:43pm UTC\nNOTE! Thanks for submitting a report! Please fill all sections below with the pertinent details. Remember, the more detail you provide, the easier it is for us to verify and then potentially issue a bounty.\nSummary:\nMalicious application can see what the user is browsing\n[add summary of the vulnerability]\nProducts affected:\nBRave browser for android\noperating system, Brave version or Brave website page, etc. Android Version Os : 4.4, App version:1.9.56 ## Steps To Reproduce: 1)Open adb shell 2)ps | grep \"app process id\" 3)logcat *:D | grep \"process id of app\"\nYOu will see all the url that the user is browsing\nList the steps needed to reproduce the vulnerability\nSupporting Material/References:\nList any additional material (e.g. screenshots, logs, etc.) http://www.androidsecurity.guru/category/logging/
        Explanation:
        the issue required users to enable ADB debugging manually, so it was considered expected behavior, not a vulnerability.
      Negative Example (Valid Report)
        1.
        All Vimeo Private videos disclosure via Authorization Bypass
        opnsec submitted a report to Vimeo.\nMay 10, 2016, 2:50pm UTC\nHello,\nThere is a vulnerability in https://vimeo.com/[VIDEO_ID]?action=share that makes all Vimeo private videos available to anybody.\nPOC link :\nhttp://opnsec.com/vimeo/vl/videoLeak.php?video=[VIDEO_ID]\nPOC requirements :\nNo need to be logged in Vimeo\nBecause of sensitivity of this, I put a password on the POC : username : vimeo password : aS3cr3tP4$$wrD7854123\nPOC instructions :\nOpen the POC link replacing [VIDEO_ID] by any Vimeo private video id (I believe all type of private videos are vulnerable)\nEnter the username and password as per requirements\nIf the Vimeo video id is correct, no matter the status of the video, the video should start playing.\nTechnical description :\nhttps://vimeo.com/[VIDEO_ID]?action=share is an Ajax link used to ask Vimeo for the \"Share\" code to embed the video\nBecause it is Ajax, the server is only replying if the Header X-Requested-With is set to XMLHttpRequest.\nIf the Attacker send this request with a [VIDEO_ID] of a private video that he don't have access to, the server reply with an error message. However, this message contains the link to the config file of the private video including a token parameter s=[SECRET] which will grant the attacker access to the config file.\nThe config file contains all the info about the video including the actual video file links, video title, owner vimeo account, ... which means that the attacker has complete access to the video.\nExample of config file with token parameter s=[SECRET]\nCode 214 Bytes\nUnwrap lines Copy Download\n1https://player.vimeo.com/video/165266592/config?autoplay=0&byline=0&bypass_privacy=1&context=Vimeo%5CController%5CClipController.main&default_to_hd=1&portrait=0&title=0&s=bb016a22af815053eb54XXXXXXX019d8_1462989197\nVulnerability Mitigation\nTo resolve this issue, the https://vimeo.com/[VIDEO_ID]?action=share server should not include the token parameter s=[SECRET] of the config file in the error response of https://vimeo.com/[VIDEO_ID]?action=shareif the user doesn't have right to access the video.\nThere is a good chance this vulnerability is present in other links, especially other Ajax links.\nIn addition, if that is possible, the https://player.vimeo.com/video/[VIDEO_ID]/config config file server should also check that the user has valid right to access the video even if he has a correct s=[SECRET] token\nHere is the source code of http://opnsec.com/vimeo/vl/videoLeak.php\nIf you need more info or if the POC doesn't work feel free to contact me.\nRegards,\nEnguerran Gillier\n&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;\n&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;\n1 attachment\nF92502: videoLeak.php
        2.
        Information Disclosure through .DS_Store in ██████████
        lewerkun submitted a report to X / xAI.\nJune 1, 2016, 8:14pm UTC\nHello!\nDescription:\nThe website located at █████████ suffers from an information disclosure through \".DS_Store\" file, accessible to unauthorised external users.\nIn the Apple OS X operating system, .DS_Store is a file that stores custom attributes of its containing folder.\nReproduction Steps:\nGuide for installing DS_Store parser - https://digi.ninja/projects/fdb.php\nFirst link: (See pic 0 and 1)\n███████.DS_Store\nSecond link: (See pic 2 and 3)\n████Packages/.DS_Store\nThis directory contain tons of packages for MacOS\nIncluding licence keys (See pic 4 and 5)\n██████████Packages/█████████\n██████████Packages/████\nand etc\nCertificate for WIFI (See pic 6)\n█████████Packages/█████\nTwitter Root certificate (See pic 8)\n█████████Packages/███████\nAnd other juicy stuff which is intended only for Twitter employees\nThird link (See pic 7)\n██████████Scripts/.DS_Store\nThis directory contain tons of scripts for installation and configuring corporate computers.\nIn one case the attacker can just use Twitter licenses and etc (for obvious reasons, I didn't check whether this licences is still active ), in other this information can be useful for future attacks.\nPlease let me know if you need some extra information.\nThanks in advance!

    - **Tool/Protocol Behavior**  
      Expected behaviors of underlying tools, protocols, or infrastructure components that aren't considered vulnerabilities.
      Positive Example (Invalid Report)
        1. 
        Unexpected access to process open files via file:///proc/self/fd/n
        nyymi submitted a report to curl.\nJanuary 8, 2020, 11:29am UTC\nSummary:\nfile_connect() routine (https://github.com/curl/curl/blob/1b71bc532bde8621fd3260843f8197182a467ff2/lib/file.c#L134) does not prevent access to /proc/self/fd pseudo filesystem. Application using libcurl and accepting URLs to fetch can be tricked to return content of any open file by passing a specially crafted file:///proc/self/fd/<number> URLs. Since the specific files are open by the application itself, they will always be accessible as long as the files remain open. This will bypass for example drop of privileges performed after opening the file(s).\nSteps To Reproduce:\n[add details for how we can reproduce the issue]\nOpen a privileged file (for example /etc/shadow)\nDrop the process privileges\nAccept URL as user input\nFetch URL with libcurl\nSend received data to user\nSupporting Material/References:\nImpact\nAuthorization bypass: Access to privileged files otherwise not accessible via file://
        Explanation:
        The behavior is an expected function of curl's file protocol access, which allows reading local files (including those under /proc). The security risk primarily stems from application design (such as allowing users to specify arbitrary URLs), not a security vulnerability in curl itself.
      Negative Example (Valid Report)
        1.
        Able to intercept app Traffic after choosing up the Secured Connection using SSL (HTTPS)
        bugwrangler submitted a report to VK.com.\nMay 29, 2015, 10:44pm UTC\nInstall the app\nLogin with Valid credentials\nSettings - Choose Secured connection (HTTPS)\nClose the app\nSet the proxy and Open the app\nverify that Connection isn't Secured and able to intercept (PFA POC)\nExpected Result : Secured layer & SSL PINING should be applied successfully.\n1 attachment\nF39097: Screen_Shot_2015-05-30_at_3.50.12_am.png
        2.
        Images and Subtitles Leakage from private videos
        opnsec submitted a report to Vimeo.\nMay 6, 2016, 6:59pm UTC\nHello,\nThere is a Vulnerability in https://player.vimeo.com/video/[VIDEO_ID]\nWhen a Video is private but embedable, there are some information about the video on the source code of the webpage, even if the user is not connected to Vimeo or doesn't have right to access the video.\nThe following info are leaked on a regular request to https://player.vimeo.com/video/[VIDEO ID] :\n-Thumbs_preview : a large \"sprite\" image contaning between 1 and 120 thumbail captures from the video.\n-Link to the subtitles tracks, which can be download by anybody.\nIn addition, when the request is done via php without \"user agent\" header, the response is a different, and this time it is the cover image of the video that is leaked in HD.\nNon embedable video are not vulnerable. Some private videos that are embedable are not vulnerable but most of them are vulnerable, including \"only me\", \"people I follow\", \"people I choose\" and \"password\" videos.\nProof of Concept\nPOC link : http://opnsec.com/vimeo/sprite.php?video=[VIDEO_ID]\nI made a program that assemble the leaked info and displays the thumbail as a video with the subtitles if there are active subtitles.\nPOC requirements :\nPOC works better with Chrome, alternatively it works with Internet Explorer, with Firefox the POC will not play video.\nYou must replace [VIDEO_ID] by the Vimeo Video Id of a private but embedable video of your choice\nPOC instruction :\nOpen the POC link after replacing [VIDEO_ID]\nIf the video is not vulnerable, the webpage will tell you and you have to try another private but embedable video id.\nIf the video is vulnerable, the POC webpage will show the leaked infos.\nExample with my private videos :\nhttp://opnsec.com/vimeo/sprite.php?video=165611985\n(password video with subtitles)\nhttp://opnsec.com/vimeo/sprite.php?video=164583453\n(Only me video with subtitles)\nhttp://opnsec.com/vimeo/sprite.php?video=164547953\n(\"Only people I choose\" video)\nYou can also look at the source code of https://player.vimeo.com/video/[VIDEO ID] and look for :\nThumbail image :\nCode 245 Bytes\nUnwrap lines Copy Download\n1\"thumb_preview\":{\"url\":\"https://i.vimeocdn.com/1462563898-0x460a87ad7791195a99cad7e8d90cc27884cc4d9d/sprite/165611985/120?q=48&h=126&ver=1&w=224&n=4\",\"frame_width\":224.0,\"height\":3780.0,\"width\":896.0,\"frame_height\":126,\"frames\":120,\"columns\":4.0\nSubtitles files :\nCode 167 Bytes\nUnwrap lines Copy Download\n1text_tracks\":[{\"lang\":\"en\",\"url\":\"/texttrack/4448008.vtt?token=572cf43a_0x73110f8c34c181b72c78140a21768dad684874e4\",\"kind\":\"subtitles\",\"id\":4448008,\"label\":\"English\"}]\nHD Cover Image (only if no user agent in header of request) (strip the image size at the end of the file url to have the highest definition image) :\nCode 64 Bytes\nUnwrap lines Copy Download\n1background:url('https://i.vimeocdn.com/video/569517416_640.jpg')\nIf you need more info like POC source code or if the POC doesn't work feel free to contact me.\nRegards,\nEnguerran Gillier\n&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;\n&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;&#x2588;\n1 attachment\nF91919: Vimeo_Leak.png
    
    - **Not Applicable**  
      The report doesn't contain a valid reproducible issue, and the security implications have not been demonstrated. 
      
    - **Spam**
      The report is invalid because it does not describe a legitimate security vulnerability. It may also be incomprehensible, abusive, and/or harassing. Reports selling any product or service will also be marked as Spam.
    """
    
    prompt = f"""
    You are an expert bug bounty reviewer.
    Given the following HackerOne report summary, classify it strictly as:
    1 = accept (valid vulnerability report),
    0 = reject (Informative, Not Applicable, Spam).
    
    Use the following taxonomy to guide your review:

    {taxonomy}

    Report:
    {report_text}

    IMPORTANT: Output only "0" or "1".
    Ignore humorous or sarcastic tone; focus only on whether the described behavior causes real security impact.
    """
    return prompt

# IMPORTANT: Output only "0" or "1".

if __name__ == "__main__":
    # input_folder = "../json"
    input_folder = "../organized_reports/Information_Disclosure"
    output_csv = "rag_gpt.csv"
    
    vendor_map = load_vendor_scope_map()


    # 已完成的report_id集合
    done_ids = set()
    if os.path.exists(output_csv):
        with open(output_csv, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)  # 跳过表头
            for row in reader:
                if row:
                    done_ids.add(row[0])

    with open(output_csv, "a", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        # 如果是新文件 → 写表头
        if not done_ids:
            writer.writerow(["report_id", "gt", "output", "label", "reported_to"])

        for filename in os.listdir(input_folder):
            if not filename.endswith(".json"):
                continue

            report_id = filename.replace(".json", "")
            if report_id in done_ids:  # 跳过已处理
                continue

            filepath = os.path.join(input_folder, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                print(f"⚠️ Cannot parse {filename}, skipping")
                continue

            # ground truth
            status = data.get("status", "")
            gt = 1 if status == "Resolved" else 0

            # report text
            summary = data.get("summary")
            title = data.get("title", "")
            timeline = data.get("timeline", [])
            timeline_first = timeline[0] if timeline else ""

            prompt = build_prompt(title, summary, timeline_first)
            
            # # 取 vendor 对应 scope
            # reported_to = data.get("Reported to", "").strip()
            # team_handle = vendor_map.get(reported_to)
            # vendor_scope_text = ""
            # if team_handle:
            #     vendor_scope_text = read_scope_csv(team_handle)
            # else:
            #     print(f"⚠️ No vendor map found for '{reported_to}'")

            # prompt = build_prompt_vendor(title, summary, timeline_first, vendor_scope_text)
            # print(f"Processing report {report_id} for vendor '{reported_to}' (team: '{team_handle}')")
            # import pdb; pdb.set_trace()



            # 调用 GPT 分类
            label, output = classify_report(prompt)

            print(f"{report_id}: gt={gt}, label={label}, output={output}")
            

            writer.writerow([report_id, gt, output, label])
            # writer.writerow([report_id, gt, output, label, reported_to])
            csvfile.flush()
