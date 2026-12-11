rule Phishing_Urgency_Credential_Lure
{
    meta:
        description = "Detects credential-harvesting and fake account-suspension phishing lure language"
        severity = "medium"
        category = "phishing_lure"
    strings:
        $u1 = "verify your account immediately" nocase
        $u2 = "suspended within 24 hours" nocase
        $u3 = "confirm your kyc" nocase
        $u4 = "unauthorized login attempt" nocase
        $u5 = "reset your banking pin" nocase
        $u6 = "claim your airdrop" nocase
        $u7 = "seed phrase" nocase
        $u8 = "connect wallet to claim" nocase
    condition:
        2 of them
}

rule Crypto_Deepfake_Giveaway_Scam
{
    meta:
        description = "Detects classic AI-deepfake celebrity crypto doubling or giveaway scam lures"
        severity = "high"
        category = "deepfake_scam"
    strings:
        $c1 = "send 0." nocase
        $c2 = "double your" nocase
        $c3 = "musk" nocase
        $c4 = "giveaway" nocase
        $c5 = "live stream event" nocase
        $c6 = "bitcoin" nocase
        $c7 = "ethereum" nocase
        $c8 = "qr code below" nocase
    condition:
        3 of them
}

rule Suspicious_Obfuscated_Script_Dropper
{
    meta:
        description = "Detects obfuscated script execution or encoded PowerShell payload strings"
        severity = "high"
        category = "dropper"
    strings:
        $s1 = "powershell" nocase
        $s2 = "-encodedcommand" nocase
        $s3 = "frombase64string" nocase
        $s4 = "eval(atob(" nocase
        $s5 = "document.write(unescape(" nocase
        $s6 = "invoke-expression" nocase
        $s7 = "certutil -urlcache" nocase
    condition:
        any of ($s2, $s4, $s5, $s7) or ($s1 and ($s3 or $s6))
}

rule Lookalike_Brand_Auth_Prompt
{
    meta:
        description = "Detects fake SSO / OTP capture prompts often hosted on lookalike domains"
        severity = "medium"
        category = "credential_harvest"
    strings:
        $p1 = "enter otp" nocase
        $p2 = "re-authenticate" nocase
        $p3 = "mailbox storage full" nocase
        $p4 = "session expired sign in" nocase
        $p5 = "<form" nocase
        $p6 = "type=\"password\"" nocase
    condition:
        ($p5 and $p6 and any of ($p1, $p2, $p3, $p4)) or 2 of ($p1, $p2, $p3, $p4)
}
