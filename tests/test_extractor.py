from binding_pocket.literature.extractor import RegexResidueExtractor


def test_regex_extractor_normalizes_one_and_three_letter_codes():
    text = (
        "The catalytic binding pocket includes Asp 32 and D228. "
        "Chain A His110 forms a ligand interaction."
    )

    mentions = RegexResidueExtractor().extract(text, source="paper.txt")

    keys = {(mention.chain_id, mention.residue_name, mention.residue_number) for mention in mentions}
    assert (None, "ASP", 32) in keys
    assert (None, "ASP", 228) in keys
    assert ("A", "HIS", 110) in keys


def test_regex_extractor_rejects_common_scientific_false_positives():
    text = (
        "The His6 affinity tag was removed. The P21 space group was assigned. "
        "Morin atoms C-7 and C-3 were modeled. Acta Crystallogr. D60 is cited. "
        "The ligand binding pocket includes Lys85."
    )

    mentions = RegexResidueExtractor().extract(text, source="paper.txt")

    keys = {(mention.chain_id, mention.residue_name, mention.residue_number) for mention in mentions}
    assert (None, "LYS", 85) in keys
    assert (None, "HIS", 6) not in keys
    assert (None, "PRO", 21) not in keys
    assert (None, "CYS", 7) not in keys
    assert (None, "CYS", 3) not in keys
    assert (None, "ASP", 60) not in keys


def test_rejects_comparison_protein_residues_for_gsk3b():
    text = (
        "In DAPK1, Glu64 and Phe162 contact the ligand in the binding pocket. "
        "In GSK-3β, Lys85 and Asp133 form ATP-site ligand interactions."
    )

    result = RegexResidueExtractor().extract_with_audit(text, source="paper.txt", target="GSK3B")

    retained = {(item.residue_name, item.residue_number) for item in result.retained_residues}
    rejected = {(item.residue_name, item.residue_number, item.rejection_reason) for item in result.rejected_residues}

    assert ("LYS", 85) in retained
    assert ("ASP", 133) in retained
    assert any(name == "GLU" and number == 64 and "DAPK1" in reason for name, number, reason in rejected)
    assert any(name == "PHE" and number == 162 and "DAPK1" in reason for name, number, reason in rejected)
