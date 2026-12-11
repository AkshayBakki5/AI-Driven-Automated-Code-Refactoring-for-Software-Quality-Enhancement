# IEEE-Style References

Where a DOI is listed, bibliographic metadata was checked against its Crossref
record. The Fowler edition and year were checked against the ISBN record for
9780134757599. Titles and publication venues are recorded as published;
informal labels used in the project are not substituted for official titles.

[1] T. J. McCabe, "A complexity measure," *IEEE Transactions on Software
Engineering*, vol. SE-2, no. 4, pp. 308-320, Dec. 1976, doi:
10.1109/TSE.1976.233837.

[2] P. Oman and J. Hagemeister, "Metrics for assessing a software system's
maintainability," in *Proceedings of the Conference on Software Maintenance*,
1992, pp. 337-344, doi: 10.1109/ICSM.1992.242525.

[3] T. Mens and T. Tourwe, "A survey of software refactoring," *IEEE
Transactions on Software Engineering*, vol. 30, no. 2, pp. 126-139, Feb. 2004,
doi: 10.1109/TSE.2004.1265817.

[4] J.-L. Letouzey, "The SQALE method for evaluating technical debt," in
*Proceedings of the Third International Workshop on Managing Technical Debt
(MTD)*, 2012, pp. 31-36, doi: 10.1109/MTD.2012.6225997.

[5] J.-L. Letouzey and M. Ilkiewicz, "Managing technical debt with the SQALE
method," *IEEE Software*, vol. 29, no. 6, pp. 44-51, Nov.-Dec. 2012, doi:
10.1109/MS.2012.129.

[6] Z. Chen, L. Chen, W. Ma, and B. Xu, "Detecting code smells in Python
programs," in *Proceedings of the 2016 International Conference on Software
Analysis, Testing and Evolution (SATE)*, 2016, pp. 18-23, doi:
10.1109/SATE.2016.10.

[7] M. Fowler, *Refactoring: Improving the Design of Existing Code*, 2nd ed.
Boston, MA, USA: Addison-Wesley, 2018.

[8] N. Tsantalis, A. Ketkar, and D. Dig, "RefactoringMiner 2.0," *IEEE
Transactions on Software Engineering*, vol. 48, no. 3, pp. 930-950, Mar. 2022,
doi: 10.1109/TSE.2020.3007722.

[9] Z. Zhang, Z. Xing, X. Xu, and L. Zhu, "RIdiom: Automatically refactoring
non-idiomatic Python code with Pythonic idioms," in *Proceedings of the
2023 IEEE/ACM 45th International Conference on Software Engineering:
Companion Proceedings (ICSE-Companion)*, 2023, pp. 102-106, doi:
10.1109/ICSE-COMPANION58688.2023.00034.

[10] A. Shirafuji, Y. Oda, J. Suzuki, M. Morishita, and Y. Watanobe,
"Refactoring programs using large language models with few-shot examples," in
*Proceedings of the 30th Asia-Pacific Software Engineering Conference
(APSEC)*, 2023, pp. 151-160, doi: 10.1109/APSEC60848.2023.00025.

[11] D. Wu, F. Mu, L. Shi, Z. Guo, K. Liu, W. Zhuang, Y. Zhong, and L. Zhang,
"iSMELL: Assembling LLMs with expert toolsets for code smell detection and
refactoring," in *Proceedings of the 39th IEEE/ACM International Conference on
Automated Software Engineering*, 2024, pp. 1345-1357, doi:
10.1145/3691620.3695508.

[12] D. Pomian, A. Bellur, M. Dilhara, Z. Kurbatova, E. Bogomolov, A. Sokolov,
T. Bryksin, and D. Dig, "EM-Assist: Safe automated ExtractMethod refactoring
with LLMs," in *Companion Proceedings of the 32nd ACM International Conference
on the Foundations of Software Engineering*, 2024, pp. 582-586, doi:
10.1145/3663529.3663803.

[13] A. Boloori and T. Sharma, "DPy: Code smells detection tool for Python," in
*Proceedings of the 22nd IEEE/ACM International Conference on Mining Software
Repositories (MSR)*, 2025, pp. 826-830, doi: 10.1109/MSR66628.2025.00119.

[14] K. Shivashankar and A. Martini, "PyExamine: A comprehensive,
un-opinionated smell detection tool for Python," in *Proceedings of the 22nd
IEEE/ACM International Conference on Mining Software Repositories (MSR)*,
2025, pp. 763-774, doi: 10.1109/MSR66628.2025.00114.

## Evidence and attribution notes

- The requested Chen et al. reference is titled "Detecting Code Smells in
  Python Programs"; "PySmell" is not its published title.
- The requested Fowler reference is the second edition published in 2018; the
  cited ISBN record does not support a 2019 publication date.
- RIdiom is a 2023 ICSE Companion paper. It is not the separate 2024 Pythonic
  idioms publication.
- SQALE provides a technical-debt evaluation method. The per-rule minute
  weights in this project are configured remediation-debt weights; they are
  not measurements reported by these papers or calibrated labor estimates.
- These publications motivate measurement, detection, and refactoring design.
  They do not establish that this implementation has zero rollback risk or that
  any particular transformation is universally behavior-preserving. Those
  claims require evidence from this project's tests and benchmark records.
